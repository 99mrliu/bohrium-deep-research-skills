#!/usr/bin/env python3
"""Regression suite for semantic_guard; run with python3 -m unittest discover."""
from __future__ import annotations

import json
import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "semantic_guard.py"


class Regression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        shutil.copytree(ROOT / "examples" / "input", self.root / "input")
        self.case = self.root / "input" / "case.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_guard(self, revised=None, intent=None, extra=(), output=None):
        output = output or self.root / "out"
        command = [sys.executable, str(SCRIPT),
                   "--original", str(self.root / "input" / "original.tex"),
                   "--revised", str(revised or self.root / "input" / "revised.tex"),
                   "--intent", str(intent or self.root / "input" / "intent.json"),
                   "--case", str(self.case), "--output", str(output), *extra]
        run = subprocess.run(command, text=True, capture_output=True)
        return run, json.loads((output / "result.json").read_text()) if (output / "result.json").exists() else {}

    def make_bound_receipt(self, output):
        output.mkdir(parents=True, exist_ok=True)
        source_hash = hashlib.sha256((self.root / "input" / "revised.tex").read_bytes()).hexdigest()
        (output / "main.pdf").write_bytes(b"%PDF-1.4\nsynthetic test artifact\n")
        (output / "build.log.txt").write_text("synthetic successful log\n", encoding="utf-8")
        (output / "build_stdout.txt").write_text("PASS 1\nPASS 2\n", encoding="utf-8")
        (output / "build_stderr.txt").write_text("", encoding="utf-8")
        (output / "environment.json").write_text('{"schema":"latex-semantic-guard/environment-v1"}\n', encoding="utf-8")
        (output / "diagnostics.json").write_text('{"errors":[],"warnings":[]}\n', encoding="utf-8")
        (output / "build_report.md").write_text("# Synthetic build report\n", encoding="utf-8")
        report = {"schema": "latex-semantic-guard/build-report-v1",
                  "receipt_file": "build_receipt.json", "status": "complete",
                  "source_tree_sha256": source_hash, "engine": "tectonic"}
        (output / "build_report.json").write_text(json.dumps(report) + "\n", encoding="utf-8")
        names = ["build_report.json", "build.log.txt", "build_stdout.txt", "build_stderr.txt",
                 "environment.json", "diagnostics.json", "build_report.md", "main.pdf"]
        receipt = {"schema": "latex-semantic-guard/build-receipt-v2", "status": "complete",
                   "converged": True, "source_tree_sha256": source_hash, "engine": "tectonic",
                   "engine_version": "synthetic-test", "platform": "synthetic-test",
                   "passes": [{"pass": 1, "returncode": 0, "state_converged": False,
                               "command": ["tectonic", "revised.tex"]},
                              {"pass": 2, "returncode": 0, "state_converged": True,
                               "command": ["tectonic", "revised.tex"]}],
                   "pdf_present": True, "undefined_references": [], "undefined_citations": [],
                   "preflight": {"status": "passed", "errors": [], "checks": [], "dependencies": []},
                   "artifact_sha256": {name: hashlib.sha256((output / name).read_bytes()).hexdigest()
                                       for name in names}}
        (output / "build_receipt.json").write_text(json.dumps(receipt) + "\n", encoding="utf-8")

    def test_forged_compile_receipt_cannot_claim_complete(self):
        # The old implementation trusts this unverified self-declaration.
        receipt = self.root / "forged.txt"
        receipt.write_text('{"returncode": 0, "pdf_present": true}\n', encoding="utf-8")
        run, result = self.run_guard(extra=("--compile-status", "passed",
                                            "--compile-evidence", str(receipt)))
        self.assertEqual(run.returncode, 0)
        self.assertNotEqual(result["status"], "complete", "unverified receipt was accepted")

    def test_undeclared_inline_math_change_is_rejected(self):
        source = (self.root / "input" / "revised.tex").read_text(encoding="utf-8")
        revised = self.root / "inline.tex"
        revised.write_text(source.replace(r"$y=2x+1$", r"$y=3x+1$"), encoding="utf-8")
        run, result = self.run_guard(revised=revised)
        self.assertEqual(run.returncode, 3, "inline formula escaped the protected-object audit")
        self.assertEqual(result["status"], "partial")

    def test_declared_inline_math_change_passes(self):
        intent_file = self.root / "intent-inline.json"
        intent = json.loads((self.root / "input" / "intent.json").read_text())
        intent["allowed_changes"].append({"kind": "inline_math", "before": r"$y=2x+1$",
                                          "after": r"$y=3x+1$", "reason": "synthetic correction",
                                          "source": "task.md:L1"})
        intent_file.write_text(json.dumps(intent), encoding="utf-8")
        source = (self.root / "input" / "revised.tex").read_text(encoding="utf-8")
        revised = self.root / "inline.tex"
        revised.write_text(source.replace(r"$y=2x+1$", r"$y=3x+1$"), encoding="utf-8")
        run, _ = self.run_guard(revised=revised, intent=intent_file)
        self.assertEqual(run.returncode, 0)

    def test_duplicate_label_fails(self):
        source = (self.root / "input" / "revised.tex").read_text(encoding="utf-8")
        revised = self.root / "duplicate.tex"
        revised.write_text(source.replace(r"\end{document}", "\\label{tab:data}\n" + r"\end{document}"), encoding="utf-8")
        run, result = self.run_guard(revised=revised)
        self.assertEqual(run.returncode, 3)
        self.assertIn("tab:data", result["semantic_audit"]["duplicate_labels"])

    def test_missing_compile_evidence_is_partial(self):
        run, result = self.run_guard(extra=("--compile-status", "passed",
                                            "--compile-evidence", "missing.txt"))
        self.assertIn(run.returncode, (0, 2))
        if result:
            self.assertNotEqual(result["status"], "complete")

    def test_unused_declaration_is_not_complete(self):
        intent_file = self.root / "unused.json"
        intent = json.loads((self.root / "input" / "intent.json").read_text())
        intent["allowed_changes"].append({"kind": "math", "before": "a", "after": "b",
                                          "reason": "not observed", "source": "task.md:L1"})
        intent_file.write_text(json.dumps(intent), encoding="utf-8")
        run, result = self.run_guard(intent=intent_file)
        self.assertEqual(run.returncode, 3)
        self.assertEqual(result["semantic_audit"]["unused_declarations"], 1)

    def test_broken_reference_fails(self):
        source = (self.root / "input" / "revised.tex").read_text(encoding="utf-8")
        revised = self.root / "broken.tex"
        revised.write_text(source.replace(r"\ref{eq:relation}", r"\ref{eq:missing}"), encoding="utf-8")
        intent_file = self.root / "reference.json"
        intent = json.loads((self.root / "input" / "intent.json").read_text())
        intent["allowed_changes"].append({"kind": "reference", "before": "eq:relation",
                                          "after": "eq:missing", "reason": "synthetic", "source": "task.md:L1"})
        intent_file.write_text(json.dumps(intent), encoding="utf-8")
        run, result = self.run_guard(revised=revised, intent=intent_file)
        self.assertEqual(run.returncode, 3)
        self.assertIn("eq:missing", result["semantic_audit"]["broken_references"])

    def test_directory_mode_cross_file_reference_and_delivery(self):
        old, new = self.root / "old", self.root / "new"
        for tree in (old, new):
            (tree / "sections").mkdir(parents=True)
            (tree / "main.tex").write_text("\\begin{document}\\input{sections/body}\\end{document}\n")
            (tree / "sections" / "body.tex").write_text("\\section{Result}\\label{sec:r}See \\ref{sec:r}.\n")
        output = self.root / "tree-out"
        # A deliberately empty intent is valid because nothing changed.
        intent_path = self.root / "input" / "intent-empty.json"
        intent_path.write_text('{"allowed_changes": []}')
        run = subprocess.run([sys.executable, str(SCRIPT), "--original", str(old),
                              "--revised", str(new), "--main", "main.tex", "--intent",
                              str(intent_path), "--case", str(self.case),
                              "--output", str(output)], text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue((output / "project" / "sections" / "body.tex").is_file())
        self.assertEqual((output / "main.tex").read_text(), (new / "main.tex").read_text())

    def test_semantic_outputs_are_byte_deterministic(self):
        first, _ = self.run_guard(output=self.root / "det-a")
        second, _ = self.run_guard(output=self.root / "det-b")
        self.assertEqual(first.returncode, 0)
        self.assertEqual(second.returncode, 0)
        for name in ("change_records.json", "semantic_report.md", "result.json", "main.tex",
                     "source_diff.txt", "file_manifest.json", "review_checklist.md"):
            self.assertEqual((self.root / "det-a" / name).read_bytes(),
                             (self.root / "det-b" / name).read_bytes(), name)

    def test_undeclared_documentclass_change_is_rejected(self):
        source = (self.root / "input" / "revised.tex").read_text(encoding="utf-8")
        revised = self.root / "class-change.tex"
        revised.write_text(source.replace(r"\documentclass{article}", r"\documentclass{report}"), encoding="utf-8")
        run, result = self.run_guard(revised=revised)
        self.assertEqual(run.returncode, 3, "template class changed outside the declared scope")
        self.assertEqual(result["status"], "partial")

    def test_undeclared_table_layout_change_is_rejected(self):
        source = (self.root / "input" / "revised.tex").read_text(encoding="utf-8")
        revised = self.root / "layout-change.tex"
        revised.write_text(source.replace(r"\begin{tabular}{lcc}", r"\begin{tabular}{p{3cm}cc}"), encoding="utf-8")
        run, result = self.run_guard(revised=revised)
        self.assertEqual(run.returncode, 3, "column widths changed outside the declared scope")
        self.assertEqual(result["status"], "partial")

    def test_citation_missing_from_bib_is_rejected(self):
        old, new = self.root / "bib-old", self.root / "bib-new"
        for tree in (old, new):
            tree.mkdir()
            (tree / "main.tex").write_text(
                "\\documentclass{article}\\begin{document}See \\cite{missing:key}.\\end{document}\n",
                encoding="utf-8")
            (tree / "refs.bib").write_text(
                "@article{present:key, title={Present}, author={A. Author}, year={2024}}\n",
                encoding="utf-8")
        intent = self.root / "bib-intent.json"
        intent.write_text('{"allowed_changes": []}', encoding="utf-8")
        output = self.root / "bib-out"
        run = subprocess.run([sys.executable, str(SCRIPT), "--original", str(old),
                              "--revised", str(new), "--intent", str(intent),
                              "--case", str(self.case), "--output", str(output)],
                             text=True, capture_output=True)
        result = json.loads((output / "result.json").read_text())
        self.assertEqual(run.returncode, 3, "citation closure ignored the project bibliography")
        self.assertIn("missing:key", result["semantic_audit"]["missing_citations"])

    def test_source_file_deletion_is_rejected(self):
        old, new = self.root / "del-old", self.root / "del-new"
        for tree in (old, new):
            tree.mkdir()
            (tree / "main.tex").write_text("\\documentclass{article}\\begin{document}Body.\\end{document}\n", encoding="utf-8")
        (old / "appendix.tex").write_text("Synthetic appendix.\n", encoding="utf-8")
        intent = self.root / "del-intent.json"
        intent.write_text('{"allowed_changes": []}', encoding="utf-8")
        output = self.root / "del-out"
        run = subprocess.run([sys.executable, str(SCRIPT), "--original", str(old),
                              "--revised", str(new), "--intent", str(intent),
                              "--case", str(self.case), "--output", str(output)],
                             text=True, capture_output=True)
        self.assertEqual(run.returncode, 3, "silent deletion of an editable source file escaped audit")

    def test_schema_valid_but_unbound_receipt_is_not_complete(self):
        output = self.root / "forged-bound-out"
        output.mkdir()
        (output / "main.pdf").write_bytes(b"%PDF-1.4\nnot a real build\n")
        (output / "build.log.txt").write_text("fake successful log\n", encoding="utf-8")
        (output / "build_report.json").write_text('{"status":"complete"}\n', encoding="utf-8")
        source_hash = hashlib.sha256((self.root / "input" / "revised.tex").read_bytes()).hexdigest()
        receipt = {
            "schema": "latex-semantic-guard/build-receipt-v1",
            "status": "complete", "converged": True,
            "source_tree_sha256": source_hash, "engine": "tectonic",
            "engine_version": "forged", "platform": "forged",
            "passes": [
                {"pass": 1, "returncode": 0, "state_converged": False},
                {"pass": 2, "returncode": 0, "state_converged": True},
            ],
            "pdf_present": True, "undefined_references": [], "undefined_citations": [],
        }
        (output / "build_receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        run, result = self.run_guard(output=output, extra=("--compile-status", "passed",
                                                           "--compile-evidence", "build_receipt.json"))
        self.assertEqual(run.returncode, 0)
        self.assertNotEqual(result["status"], "complete", "receipt was not bound to real build artifacts")

    def test_tampered_bound_artifact_is_not_complete(self):
        output = self.root / "tamper-out"
        self.make_bound_receipt(output)
        (output / "build.log.txt").write_text("tampered after receipt creation\n", encoding="utf-8")
        run, result = self.run_guard(output=output, extra=("--compile-status", "passed",
                                                           "--compile-evidence", "build_receipt.json"))
        self.assertEqual(run.returncode, 0)
        self.assertNotEqual(result["status"], "complete")
        self.assertIn("hash mismatch", result["compilation"]["evidence"])

    def test_unknown_output_contract_field_prevents_complete(self):
        case = json.loads(self.case.read_text())
        case["output_contract"]["custom_evidence"] = "path to task-specific evidence"
        case_path = self.root / "case-extra.json"
        case_path.write_text(json.dumps(case), encoding="utf-8")
        output = self.root / "contract-out"
        self.make_bound_receipt(output)
        old_case = self.case
        self.case = case_path
        try:
            run, result = self.run_guard(output=output, extra=("--compile-status", "passed",
                                                               "--compile-evidence", "build_receipt.json"))
        finally:
            self.case = old_case
        self.assertEqual(run.returncode, 0)
        self.assertEqual(result["status"], "partial")
        self.assertIn("custom_evidence", result["output_contract_pending"])

    def test_result_supplement_completes_unknown_contract_field(self):
        case = json.loads(self.case.read_text())
        case["output_contract"]["custom_evidence"] = "path to task-specific evidence"
        case_path = self.root / "case-supplement.json"
        case_path.write_text(json.dumps(case), encoding="utf-8")
        supplement = self.root / "supplement.json"
        supplement.write_text(json.dumps({"custom_evidence": "evidence/task-specific.txt"}), encoding="utf-8")
        output = self.root / "supplement-out"
        self.make_bound_receipt(output)
        old_case = self.case
        self.case = case_path
        try:
            run, result = self.run_guard(output=output, extra=("--compile-status", "passed",
                                                               "--compile-evidence", "build_receipt.json",
                                                               "--result-supplement", str(supplement)))
        finally:
            self.case = old_case
        self.assertEqual(run.returncode, 0)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["custom_evidence"], "evidence/task-specific.txt")
        self.assertEqual(result["output_contract_pending"], [])

    def test_completion_blocker_forces_partial(self):
        supplement = self.root / "blocker.json"
        supplement.write_text(json.dumps({"completion_blockers": ["Unit needs author confirmation"]}), encoding="utf-8")
        output = self.root / "blocker-out"
        self.make_bound_receipt(output)
        run, result = self.run_guard(output=output, extra=("--compile-status", "passed",
                                                           "--compile-evidence", "build_receipt.json",
                                                           "--result-supplement", str(supplement)))
        self.assertEqual(run.returncode, 0)
        self.assertEqual(result["status"], "partial")
        self.assertIn("Unit needs author confirmation", result["uncertainty"])

    def test_template_fixture_materializes_runnable_files(self):
        work = self.root / "materialized"
        run = subprocess.run([sys.executable, str(ROOT / "examples" / "template-migration" / "materialize.py"),
                              "--work", str(work)], text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        for name in ("original", "revised"):
            self.assertTrue((work / name / "synthconf.cls").is_file())
            self.assertTrue((work / name / "refs.bib").is_file())
            self.assertFalse((work / name / "synthconf.cls.txt").exists())
            self.assertFalse((work / name / "refs.bib.txt").exists())

    @unittest.skipUnless(shutil.which("tectonic"), "Tectonic is not installed")
    def test_real_tectonic_end_to_end_receipt_is_accepted(self):
        output = self.root / "real-build-out"
        compile_run = subprocess.run([
            sys.executable, str(ROOT / "scripts" / "latex_compile.py"),
            "--project", str(self.root / "input" / "revised.tex"),
            "--work", str(self.root / "real-work"), "--output", str(output),
            "--engine", "tectonic", "--max-passes", "4"],
            text=True, capture_output=True)
        self.assertEqual(compile_run.returncode, 0, compile_run.stderr)
        receipt = json.loads((output / "build_receipt.json").read_text())
        self.assertEqual(receipt["status"], "complete")
        self.assertGreaterEqual(len(receipt["passes"]), 2)
        run, result = self.run_guard(output=output, extra=("--compile-status", "passed",
                                                           "--compile-evidence", "build_receipt.json"))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(result["status"], "complete")


if __name__ == "__main__":
    unittest.main()
