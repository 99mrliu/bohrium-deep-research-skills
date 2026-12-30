#!/usr/bin/env python3
"""Synthetic regressions for common real-project LaTeX forms and result honesty."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import latex_compile  # noqa: E402

GUARD = ROOT / "scripts" / "semantic_guard.py"


class ProjectAdaptationRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.intent = self.root / "intent.json"
        self.intent.write_text('{"allowed_changes": []}\n', encoding="utf-8")
        self.case = self.root / "case.json"
        self.case.write_text(json.dumps({
            "case_id": "SYNTHETIC-ADAPT-003",
            "output_contract": {
                "status": "complete or partial",
                "sources": "array",
                "uncertainty": "array",
                "change_records": "array",
            },
        }), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def project(self, main_text: str) -> tuple[Path, Path]:
        project = self.root / "project"
        project.mkdir()
        main = project / "main.tex"
        main.write_text(main_text, encoding="utf-8")
        return project, main

    def run_guard(self, project: Path, case: Path | None = None,
                  supplement: Path | None = None):
        output = self.root / "output"
        command = [sys.executable, str(GUARD),
                   "--original", str(project), "--revised", str(project),
                   "--main", "main.tex", "--intent", str(self.intent),
                   "--case", str(case or self.case), "--output", str(output)]
        if supplement:
            command += ["--result-supplement", str(supplement)]
        run = subprocess.run(command, text=True, capture_output=True)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        return run, result

    def test_comma_separated_bibliographies_resolve(self):
        project, main = self.project(
            "\\documentclass{article}\n\\begin{document}\n"
            "Synthetic text.\\bibliography{refs,supplement}\n\\end{document}\n")
        (project / "refs.bib").write_text("", encoding="utf-8")
        (project / "supplement.bib").write_text("", encoding="utf-8")
        report = latex_compile.preflight_project(project, main, [], None)
        self.assertEqual(report["status"], "passed", report["errors"])

    def test_bbl_only_bibliography_is_a_valid_dependency(self):
        project, main = self.project(
            "\\documentclass{article}\n\\begin{document}\n"
            "Synthetic text.\\bibliography{refs}\n\\end{document}\n")
        (project / "refs.bbl").write_text(
            "\\begin{thebibliography}{1}\\end{thebibliography}\n", encoding="utf-8")
        report = latex_compile.preflight_project(project, main, [], None)
        self.assertEqual(report["status"], "passed", report["errors"])

    def test_extensionless_graphic_resolves_to_pdf(self):
        project, main = self.project(
            "\\documentclass{article}\n\\begin{document}\n"
            "\\includegraphics{figures/result}\n\\end{document}\n")
        (project / "figures").mkdir()
        (project / "figures" / "result.pdf").write_bytes(b"%PDF-1.4\nsynthetic fixture\n")
        report = latex_compile.preflight_project(project, main, [], None)
        self.assertEqual(report["status"], "passed", report["errors"])

    def test_multi_key_cleveref_checks_each_label(self):
        project, _ = self.project(
            "\\documentclass{article}\n\\begin{document}\n"
            "\\section{A}\\label{sec:a}\\section{B}\\label{sec:b}\n"
            "See \\cref{sec:a,sec:b}.\n\\end{document}\n")
        run, result = self.run_guard(project)
        self.assertEqual(run.returncode, 0, result["semantic_audit"])
        self.assertEqual(result["semantic_audit"]["broken_references"], [])

    def test_parenthesized_bib_entry_supports_citation_closure(self):
        project, _ = self.project(
            "\\documentclass{article}\n\\begin{document}\n"
            "See \\cite{valid:key,missing:key}.\\bibliography{refs}\n\\end{document}\n")
        (project / "refs.bib").write_text(
            "@article(valid:key, author={A. Author}, title={Synthetic}, year={2024})\n",
            encoding="utf-8")
        run, result = self.run_guard(project)
        self.assertEqual(run.returncode, 3, result["semantic_audit"])
        self.assertEqual(result["semantic_audit"]["missing_citations"], ["missing:key"])

    def test_nested_pending_contract_value_is_reported(self):
        project, _ = self.project(
            "\\documentclass{article}\\begin{document}Synthetic.\\end{document}\n")
        case = self.root / "case-nested.json"
        case.write_text(json.dumps({
            "case_id": "SYNTHETIC-ADAPT-003",
            "output_contract": {"custom_evidence": "object", "status": "string"},
        }), encoding="utf-8")
        supplement = self.root / "supplement.json"
        supplement.write_text(json.dumps({
            "custom_evidence": {"path": "PENDING", "note": "not yet generated"},
        }), encoding="utf-8")
        run, result = self.run_guard(project, case=case, supplement=supplement)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(result["status"], "partial")
        self.assertIn("custom_evidence", result["output_contract_pending"])

    def test_review_checklist_points_to_generated_diff(self):
        project, _ = self.project(
            "\\documentclass{article}\\begin{document}Synthetic.\\end{document}\n")
        run, _ = self.run_guard(project)
        self.assertEqual(run.returncode, 0, run.stderr)
        checklist = (self.root / "output" / "review_checklist.md").read_text(encoding="utf-8")
        self.assertIn("source_diff.txt", checklist)
        self.assertNotIn("source_diff.patch", checklist)

    def test_change_record_null_endpoints_are_not_pending(self):
        fixture = ROOT / "examples" / "template-migration"
        work = self.root / "materialized"
        materialize = subprocess.run(
            [sys.executable, str(fixture / "materialize.py"), "--work", str(work)],
            text=True, capture_output=True)
        self.assertEqual(materialize.returncode, 0, materialize.stderr)
        output = self.root / "template-output"
        run = subprocess.run([
            sys.executable, str(GUARD),
            "--original", str(work / "original"), "--revised", str(work / "revised"),
            "--main", "main.tex", "--intent", str(fixture / "input" / "intent.json"),
            "--case", str(fixture / "input" / "case.json"), "--output", str(output),
        ], text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertTrue(any(item["before"] is None or item["after"] is None
                            for item in result["change_records"]))
        self.assertEqual(result["output_contract_pending"], [])


if __name__ == "__main__":
    unittest.main()
