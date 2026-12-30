#!/usr/bin/env python3
"""Failure-first regressions for real JATS, dimensions, and contract scaffolding."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
FIXTURE = SKILL / "examples" / "fixture"
REAL_EXCERPT = SKILL / "examples" / "real_public" / "plos-pone-0254749-excerpt.xml.txt"
sys.path.insert(0, str(SCRIPTS))

from scaffold_analysis import build_skeleton  # noqa: E402
from units import parse_unit  # noqa: E402


class R3RealXMLTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="formula-r3-test-")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def make_input(self, name, xml=None, source_path=None):
        root = self.root / name
        (root / "input/artifacts").mkdir(parents=True)
        if source_path is None:
            (root / "input/artifacts/source.xml").write_text(xml, encoding="utf-8")
        else:
            shutil.copyfile(source_path, root / "input/artifacts/source.xml")
        (root / "input/task.md").write_text("Regression fixture; not an official case.", encoding="utf-8")
        case = json.loads((FIXTURE / "input/case.json").read_text(encoding="utf-8"))
        case["case_id"] = name
        case["synthetic"] = source_path is None
        case["artifacts"] = [{"path": "artifacts/source.xml", "media_type": "application/xml"}]
        (root / "input/case.json").write_text(json.dumps(case), encoding="utf-8")
        return root

    def run_extract(self, root, suffix="work"):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        work = root / suffix
        output = root / ("output" if suffix == "work" else "output-" + suffix)
        done = subprocess.run([
            sys.executable, "-B", str(SCRIPTS / "bootstrap.py"),
            "--input-dir", str(root / "input"), "--work-dir", str(work),
            "--output-dir", str(output),
        ], capture_output=True, text=True, env=env)
        if done.returncode:
            return done, work, output
        done = subprocess.run([
            sys.executable, "-B", str(SCRIPTS / "mathml_forensics.py"),
            "--manifest", str(work / "bootstrap_manifest.json"),
        ], capture_output=True, text=True, env=env)
        return done, work, output

    def test_external_doctype_named_entities_without_dtd_fetch(self):
        root = self.make_input(
            "named-entities",
            '<!DOCTYPE article PUBLIC "-//NLM//DTD JATS//EN" '
            '"https://jats.nlm.nih.gov/jats.dtd"><article><body><p>&nbsp;</p>'
            '<disp-formula id="F1"><math><mi>&alpha;</mi><mo>=</mo><mn>1</mn></math>'
            '</disp-formula></body></article>',
        )
        done, work, _ = self.run_extract(root)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        catalog = json.loads((work / "formula_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(catalog["formula_count"], 1)
        self.assertEqual(catalog["formulas"][0]["symbol_occurrences"][0]["symbol"], "α")
        self.assertIn(r"\alpha", catalog["formulas"][0]["latex"])

    def test_unknown_named_entity_still_fails_closed(self):
        root = self.make_input(
            "unknown-entity",
            '<!DOCTYPE article PUBLIC "-//NLM//DTD JATS//EN" '
            '"https://jats.nlm.nih.gov/jats.dtd"><article><math><mi>&custom;</mi></math></article>',
        )
        done, _, output = self.run_extract(root)
        self.assertNotEqual(done.returncode, 0)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")

    def test_only_formula_containers_supply_ids_and_equation_labels(self):
        root = self.make_input(
            "formula-containers",
            '<article><body><table-wrap id="table-1"><label>Table 1</label><table><tbody><tr><td>'
            '<inline-formula><math><mi>x</mi></math></inline-formula></td></tr></tbody></table></table-wrap>'
            '<p id="paragraph-1"><inline-formula><math><mi>y</mi></math></inline-formula></p>'
            '<disp-formula id="eq-1"><label>(1)</label><math><mi>z</mi></math></disp-formula>'
            '</body></article>',
        )
        done, work, _ = self.run_extract(root)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        formulas = json.loads((work / "formula_catalog.json").read_text(encoding="utf-8"))["formulas"]
        self.assertEqual([item["source_id"] for item in formulas], [None, None, "eq-1"])
        self.assertEqual([item["formula_number"] for item in formulas], [None, None, "(1)"])

    def test_real_public_table_label_is_not_an_equation_number(self):
        root = self.make_input("real-public-excerpt", source_path=REAL_EXCERPT)
        done, work, _ = self.run_extract(root)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        formulas = json.loads((work / "formula_catalog.json").read_text(encoding="utf-8"))["formulas"]
        self.assertEqual(len(formulas), 2)
        self.assertIsNone(formulas[0]["formula_number"])
        self.assertEqual(formulas[1]["formula_number"], "(1)")

    def test_scaffold_preserves_contract_array_and_object_types(self):
        manifest = {
            "case_id": "typed-contract",
            "synthetic": True,
            "required_fields": ["case_id", "status", "answer", "items", "metadata"],
            "contract_properties": {
                "answer": {"type": "string"},
                "items": {"type": "array"},
                "metadata": {"type": "object"},
            },
        }
        skeleton = build_skeleton(manifest, {"formulas": []})
        self.assertEqual(skeleton["contract_payload"]["items"], [])
        self.assertEqual(skeleton["contract_payload"]["metadata"], {})

    def test_coulomb_has_ampere_second_dimension(self):
        self.assertEqual(parse_unit("C"), parse_unit("A*s"))


if __name__ == "__main__":
    unittest.main()
