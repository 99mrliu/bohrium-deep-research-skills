#!/usr/bin/env python3
"""Regression suite for semantic_guard; run with python3 -m unittest discover."""
from __future__ import annotations

import json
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
        for name in ("change_records.json", "semantic_report.md", "result.json", "main.tex"):
            self.assertEqual((self.root / "det-a" / name).read_bytes(),
                             (self.root / "det-b" / name).read_bytes(), name)


if __name__ == "__main__":
    unittest.main()
