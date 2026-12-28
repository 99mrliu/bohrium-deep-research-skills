#!/usr/bin/env python3
"""Synthetic regression + content-gap suite for signal-anomaly-auditor.

Stdlib only. Run against any skill directory:

    SIGNAL_AUDIT_SKILL_DIR=/path/to/skill python3 tests/test_signal_audit.py

Default skill dir is the parent of this tests/ directory. Tests 01-09 reproduce
content gaps (they FAIL on the 72.67 baseline and PASS after the content-only
increment). Tests 10-20 are behavior guards that PASS on both baseline and final,
proving the increment added no new rejection gate and changed no numeric method.
All data are synthetic; nothing here is a formal case answer.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
SKILL_DIR = Path(os.environ.get("SIGNAL_AUDIT_SKILL_DIR", HERE.parents[1])).resolve()
SCRIPT = SKILL_DIR / "scripts" / "signal_audit.py"
EXAMPLE = SKILL_DIR / "example"


def run_cmd(args):
    proc = subprocess.run([sys.executable, str(SCRIPT)] + args,
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="signal-audit-test-"))
        self.input = self.tmp / "input"
        self.work = self.tmp / "work"
        self.output = self.tmp / "output"
        for d in (self.input, self.work, self.output):
            d.mkdir(parents=True, exist_ok=True)
        for name in ("case.json", "task.md", "observations.csv", "paired.csv", "conclusions.json"):
            shutil.copy(EXAMPLE / name, self.input / name)
        self.result_path = self.output / "result.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def common(self):
        return ["--case", str(self.input / "case.json"),
                "--task", str(self.input / "task.md"),
                "--work", str(self.work),
                "--output", str(self.result_path)]

    def pipeline(self, conclusions=None, paired=True):
        rc, _, err = run_cmd(["init"] + self.common())
        self.assertEqual(rc, 0, err)
        args = ["analyze"] + self.common() + ["--observations", str(self.input / "observations.csv")]
        if paired:
            args += ["--paired", str(self.input / "paired.csv")]
        rc, _, err = run_cmd(args)
        self.assertEqual(rc, 0, err)
        concl = conclusions if conclusions is not None else str(self.input / "conclusions.json")
        rc, _, err = run_cmd(["finalize"] + self.common() + ["--conclusions", concl])
        return rc, err

    def analyze_only(self, paired=True):
        run_cmd(["init"] + self.common())
        args = ["analyze"] + self.common() + ["--observations", str(self.input / "observations.csv")]
        if paired:
            args += ["--paired", str(self.input / "paired.csv")]
        rc, _, err = run_cmd(args)
        self.assertEqual(rc, 0, err)
        return read_json(self.work / "analysis.json")

    def write_conclusions(self, doc):
        path = self.input / "custom_conclusions.json"
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)


# ---------------------------------------------------------------------------
# Content-gap reproduction (FAIL on baseline, PASS after content increment)
# ---------------------------------------------------------------------------
class ContentGap(AuditTest):
    def test_01_series_trend_text(self):
        a = self.analyze_only()
        by = {s["series_id"]: s for s in a["series_summary"]}
        for sid, s in by.items():
            self.assertIn("trend_text", s, sid)
            self.assertIsInstance(s["trend_text"], str)
            self.assertTrue(s["trend_text"].strip(), sid)
        self.assertIn("increasing", by["curve_A"]["trend_text"])
        self.assertIn("0.8897", by["curve_D"]["trend_text"])

    def test_02_envelope_finding_context(self):
        a = self.analyze_only()
        d = [f for f in a["descriptive_findings"]
             if f["id"].startswith("envelope:") and f["id"].endswith("curve_D")][0]
        text = d["text"]
        for token in ("18", "median", "MAD", "15", "21", "scaled"):
            self.assertIn(token, text, token)
        th = d["evidence"][0]["threshold"]
        self.assertEqual(th["leave_one_out_median"], 18.0)
        self.assertIn("envelope_lower", th)
        self.assertIn("envelope_upper", th)
        self.assertEqual(th["scaled_deviation"], 5.0)

    def test_03_zero_mad_flag_distinguished(self):
        a = self.analyze_only()
        b = [f for f in a["descriptive_findings"]
             if f["id"].startswith("envelope:") and f["id"].endswith("curve_B")][0]
        d = [f for f in a["descriptive_findings"]
             if f["id"].startswith("envelope:") and f["id"].endswith("curve_D")][0]
        self.assertEqual(b.get("flag_kind"), "zero_mad_only")
        self.assertEqual(d.get("flag_kind"), "scaled_outlier")
        self.assertIn("MAD=0", b["text"])

    def test_04_qc_summary(self):
        a = self.analyze_only()
        self.assertIn("qc_summary", a)
        qs = a["qc_summary"]
        self.assertIsInstance(qs["counts"], dict)
        self.assertTrue(qs["notes"])
        self.assertIn("saturation_not_assessed", qs["counts"])
        self.assertIn("replication_not_assessable", qs["counts"])

    def test_05_trend_findings(self):
        a = self.analyze_only()
        trend_ids = {f["id"] for f in a["descriptive_findings"] if f["id"].startswith("trend:")}
        for sid in ("curve_A", "curve_B", "curve_C", "curve_D"):
            self.assertTrue(any(sid in t for t in trend_ids), sid)

    def test_06_paired_per_split_differences(self):
        a = self.analyze_only()
        p = [f for f in a["descriptive_findings"] if f["id"] == "paired-sign-flip"][0]
        ev = p["evidence"][0]
        self.assertIn("per_split_differences", ev)
        self.assertEqual(len(ev["per_split_differences"]), 5)

    def test_07_example_conclusions_depth(self):
        doc = read_json(EXAMPLE / "conclusions.json")
        cf = doc["contract_fields"]
        self.assertGreaterEqual(len(cf["trends"]), 2)
        self.assertGreaterEqual(len(cf["cause_candidates"]), 2)
        for c in cf["cause_candidates"]:
            self.assertIn("support", c)
            self.assertIn("opposition", c)
            self.assertIn("causal_risk", c)
        self.assertGreaterEqual(len(cf["recheck_steps"]), 2)
        for r in cf["recheck_steps"]:
            self.assertTrue(r.get("action"))
            self.assertTrue(r.get("decision_criterion"))
        self.assertGreaterEqual(len(cf["next_experiments"]), 2)
        for n in cf["next_experiments"]:
            self.assertTrue(n.get("change"))
            self.assertTrue(n.get("distinguishes"))
        plan = cf["experimental_plan"]
        for key in ("hypothesis", "variables", "controls", "parameters", "resources", "criteria"):
            self.assertIn(key, plan, key)
        er = cf["evidence_and_risks"]
        for key in ("assumptions", "risks", "thresholds"):
            self.assertIn(key, er, key)
        self.assertIn("items", cf["confirmations"])
        self.assertIn("note", cf["confirmations"])

    def test_08_submission_md(self):
        path = SKILL_DIR / "SUBMISSION.md"
        self.assertTrue(path.exists(), "SUBMISSION.md missing")
        text = path.read_text(encoding="utf-8")
        for token in ("好任务", "好作品", "好效果"):
            self.assertIn(token, text)

    def test_09_guide_and_adapters(self):
        guide = SKILL_DIR / "references" / "interpretation-guide.md"
        adapters = SKILL_DIR / "references" / "case-adapters.md"
        self.assertTrue(guide.exists())
        self.assertTrue(adapters.exists())
        g = guide.read_text(encoding="utf-8")
        for token in ("trends", "anomalies", "cause_candidates", "recheck_steps", "next_experiments"):
            self.assertIn(token, g)
        ad = adapters.read_text(encoding="utf-8")
        for token in ("bending", "Iris", "Cefixime"):
            self.assertIn(token, ad)


# ---------------------------------------------------------------------------
# Behavior guards (PASS on baseline AND final; no new gate, no method change)
# ---------------------------------------------------------------------------
class BehaviorGuard(AuditTest):
    def test_10_end_to_end_success(self):
        rc, err = self.pipeline()
        self.assertEqual(rc, 0, err)
        r = read_json(self.result_path)
        self.assertEqual(r["status"], "success")
        self.assertEqual(r["case_id"], "synthetic-signal-audit-demo")
        for name in ("trends", "anomalies", "cause_candidates", "recheck_steps",
                     "next_experiments", "experimental_plan", "evidence_and_risks", "confirmations"):
            self.assertTrue(r.get(name), name)
        self.assertEqual(r["output_contract"]["format"], "json")

    def test_11_loo_numbers(self):
        a = self.analyze_only()
        env = a["curve_envelope"]["groups"][0]
        hd = [h for h in env["held_out_series"] if h["series_id"] == "curve_D"][0]
        m = hd["max_absolute_deviation"]
        self.assertEqual(m["absolute_deviation"], 5.0)
        self.assertEqual(m["x"], 4.0)
        self.assertEqual(m["leave_one_out_median"], 18.0)
        self.assertEqual(m["leave_one_out_mad"], 1.0)

    def test_12_paired_exact(self):
        a = self.analyze_only()
        p = a["paired_test"]
        self.assertEqual(p["status"], "exact_test_computed")
        self.assertAlmostEqual(p["observed_mean_difference"], 0.05, places=9)
        self.assertEqual(p["two_sided_p"], 0.0625)
        self.assertEqual(p["extreme_count_including_observed"], 2)
        self.assertEqual(p["enumerated_sign_flip_count"], 32)
        self.assertEqual(p["minimum_nonzero_two_sided_p"], 0.0625)

    def test_13_zero_mad_null_no_inf(self):
        a = self.analyze_only()
        env = a["curve_envelope"]["groups"][0]
        hb = [h for h in env["held_out_series"] if h["series_id"] == "curve_B"][0]
        self.assertGreater(hb["zero_mad_point_count"], 0)
        for pt in hb["points"]:
            if pt["leave_one_out_mad"] == 0:
                self.assertIsNone(pt["scaled_deviation"])
        text = json.dumps(a)
        self.assertNotIn("Infinity", text)
        self.assertNotIn("NaN", text)

    def test_14_negative_fixture_partial(self):
        doc = read_json(self.input / "conclusions.json")
        del doc["contract_fields"]["summary"]
        path = self.write_conclusions(doc)
        rc, err = self.pipeline(conclusions=path)
        self.assertEqual(rc, 2)
        r = read_json(self.result_path)
        self.assertEqual(r["status"], "partial")
        self.assertTrue(any("summary" in e for e in r["validation_errors"]))

    def test_15_no_new_gates_minimal_valid(self):
        # A thin but valid conclusion set (baseline depth) must still succeed:
        # the content increment must not introduce any new rejection gate.
        doc = {
            "status": "success",
            "conclusions": [{
                "id": "minimal",
                "text": "curve_D deviates at x=4 (synthetic).",
                "evidence": [{
                    "source": "observations.csv",
                    "columns": ["series_id", "x", "y"],
                    "series_id": "curve_D", "x": 4,
                    "threshold": {"mad_multiplier": 3.0, "leave_one_out_mad": 1.0},
                }],
            }],
            "contract_fields": {
                "summary": "Synthetic minimal summary.",
                "paired_interpretation": "mean 0.05, p=0.0625; no p<0.05.",
                "trends": [{"statement": "A/B/C linear slope 2.", "evidence": ["observations.csv::x/y"]}],
                "anomalies": {"status": "detected", "items": [{"series_id": "curve_D", "x": 4}], "evidence": ["observations.csv::curve_D"]},
                "cause_candidates": [{"statement": "synthetic shift", "support": ["task.md"], "opposition": [], "evidence": ["observations.csv::curve_D"]}],
                "recheck_steps": [{"action": "rerun analyze", "evidence": ["observations.csv::curve_D"]}],
                "next_experiments": [{"change": "add splits", "evidence": ["paired.csv::5 splits"]}],
                "experimental_plan": {"variables": ["x", "y"], "controls": ["common grid"], "resources": "stdlib", "steps": ["rerun"]},
                "evidence_and_risks": {"risks": ["LOO not causal"], "thresholds": {"mad_multiplier": 3.0}},
                "confirmations": {"items": [], "note": "none inferred"},
            },
            "sources": [],
            "uncertainty": ["synthetic only"],
            "limitations": ["synthetic example"],
            "change_records": ["reviewed synthetic table"],
        }
        path = self.write_conclusions(doc)
        rc, err = self.pipeline(conclusions=path)
        self.assertEqual(rc, 0, err)
        self.assertEqual(read_json(self.result_path)["status"], "success")

    def test_16_determinism_double_run(self):
        rc, err = self.pipeline()
        self.assertEqual(rc, 0, err)
        first_result = self.result_path.read_bytes()
        first_analysis = (self.work / "analysis.json").read_bytes()
        rc, err = self.pipeline()
        self.assertEqual(rc, 0, err)
        self.assertEqual(first_result, self.result_path.read_bytes())
        self.assertEqual(first_analysis, (self.work / "analysis.json").read_bytes())

    def test_17_qc_unit_missing_duplicate(self):
        obs = self.input / "observations.csv"
        obs.write_text(
            "series_id,x,y,group_id,unit\n"
            "s1,0,1,g,unit_a\n"
            "s1,1,2,g,unit_b\n"
            "s1,1,3,g,unit_a\n"
            "s1,2,,g,unit_a\n",
            encoding="utf-8")
        a = self.analyze_only(paired=False)
        codes = {q["code"] for q in a["qc"]}
        self.assertIn("unit_conflict", codes)
        self.assertIn("duplicate_series_x", codes)
        self.assertIn("missing_y", codes)

    def test_18_paired_n_above_16(self):
        rows = ["split,estimator,metric"]
        for i in range(17):
            rows.append("s%d,estimator_a,%f" % (i, 0.8 + i * 0.001))
            rows.append("s%d,estimator_b,%f" % (i, 0.75 + i * 0.001))
        (self.input / "paired.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        a = self.analyze_only()
        self.assertEqual(a["paired_test"]["status"], "not_computed_n_above_16")

    def test_19_saturation_explicit_only(self):
        a = self.analyze_only()
        self.assertIn("saturation_not_assessed", {q["code"] for q in a["qc"]})
        case = read_json(self.input / "case.json")
        case["audit"]["saturation"] = {"max": 25}
        (self.input / "case.json").write_text(json.dumps(case), encoding="utf-8")
        a2 = self.analyze_only()
        self.assertIn("explicit_saturation_limit_reached", {q["code"] for q in a2["qc"]})

    def test_20_contract_unparseable_partial(self):
        case = read_json(self.input / "case.json")
        case["output_contract"] = {"fields": [42]}
        (self.input / "case.json").write_text(json.dumps(case), encoding="utf-8")
        rc, err = self.pipeline()
        self.assertEqual(rc, 2)
        r = read_json(self.result_path)
        self.assertEqual(r["status"], "partial")
        self.assertTrue(r["contract_parse_error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
