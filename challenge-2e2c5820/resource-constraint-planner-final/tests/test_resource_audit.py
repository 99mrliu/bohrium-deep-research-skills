#!/usr/bin/env python3
"""Synthetic regression tests; no official case data or scores are used."""

import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / "scripts" / "resource_audit.py"
QUOTE = "Synthetic contract row 1: all values are invented for regression testing."


def citation():
    return {
        "source": "SYNTH-REGRESSION",
        "path": "evidence.txt",
        "locator": "row 1",
        "quote": QUOTE,
    }


def qualitative():
    return {
        category: [{
            "status": "pass",
            "finding": "Synthetic " + category + " review finding.",
            "evidence": citation(),
            "condition": "Recheck if the synthetic input changes.",
        }]
        for category in (
            "assumptions_variables", "controls", "equipment_materials", "time_cost",
            "parameter_ranges", "risks_anomalies", "ethics_safety",
        )
    }


def version(version_id="V1"):
    return {
        "version_id": version_id,
        "citations": [citation()],
        "qualitative_review": qualitative(),
        "parameters": [{
            "name": "temperature", "proposed_value": "37", "unit": "degC",
            "allowed": ["37", "40"], "min": "35", "max": "40",
        }],
        "parameter_constraints": [],
        "resources": [{
            "id": "R1", "kind": "equipment", "status": "on_hand", "model": "R1-X",
            "capacity": 1, "availability_windows": [["0", "20"]],
            "booked_intervals": [], "specifications": {"maximum_temperature": {"value": "50", "unit": "degC"}},
        }],
        "equipment_requirements": [{
            "step_id": "work", "resource_id": "R1", "required_model": "R1-X",
            "capability": "maximum_temperature", "value": "37", "unit": "degC", "comparison": ">=",
        }],
        "materials": [{
            "id": "reagent", "demand": {"value": "2", "unit": "mL"}, "required_by_hours": "2",
            "required_for_steps": ["work"],
            "supplies": [
                {"status": "on_hand", "value": "2", "unit": "mL"},
                {"status": "external", "value": "0", "unit": "mL", "evidence": "synthetic zero commitment"},
                {"status": "purchase", "value": "0", "unit": "mL", "lead_time_hours": "0"},
                {"status": "unavailable", "value": "0", "unit": "mL"},
            ],
        }],
        "samples": [{
            "id": "samples", "groups": 2, "samples_per_group": 4, "reserve_rate": "0.25",
            "sample_unit": "sample", "per_sample_usage": {"value": "2", "unit": "mL"},
            "available_samples": {"value": "10", "unit": "sample"},
            "available_consumable": {"value": "20", "unit": "mL"},
        }],
        "costs": [{"id": "cost", "quantity": "2", "unit_price": "10", "fixed_cost": "0", "currency": "USD", "source": "synthetic row 1"}],
        "budget": {"amount": "100", "currency": "USD"},
        "approvals": [{"id": "IRB", "status": "approved", "evidence": "synthetic approval record"}],
        "steps": [{
            "id": "work", "kind": "work", "duration_hours": "2", "predecessors": [],
            "release_hours": "0", "resources": [{"resource_id": "R1", "units": 1}],
            "evidence": "synthetic protocol row 1",
        }],
        "corrections": [],
    }


def case(output_contract=None):
    return {
        "case_id": "SYNTH-REGRESSION-001",
        "synthetic_example": True,
        "deadline_hours": "20",
        "compare_versions": True,
        "comparison_priority": ["feasibility", "hard_failures", "deadline_slack", "cost", "version_id"],
        "units": {"hour": "time", "sample": "count", "mL": "volume", "USD": "currency", "degC": "temperature"},
        "output_contract": output_contract or {
            "properties": {
                "selected_version": {"type": ["string", "null"]},
                "version_assessments": {"type": "array"},
                "feasibility_summary": {"type": "string"},
            },
            "required": ["selected_version", "version_assessments", "feasibility_summary"],
        },
    }


def review(versions=None):
    return {
        "case_id": "SYNTH-REGRESSION-001",
        "synthetic_example": True,
        "units": case()["units"],
        "contract_results": {},
        "sources": [citation()],
        "uncertainty": ["Synthetic regression input only."],
        "change_record": [{"action": "test", "detail": "Synthetic fixture created."}],
        "versions": versions or [version()],
    }


class ResourceAuditRegression(unittest.TestCase):
    def run_cli(self, case_value, review_value, input_root=False, twice=False):
        with tempfile.TemporaryDirectory(prefix="resource-audit-test-") as tmp:
            root = Path(tmp)
            case_path, review_path = root / "case.json", root / "review.json"
            case_path.write_text(json.dumps(case_value), encoding="utf-8")
            review_path.write_text(json.dumps(review_value), encoding="utf-8")
            (root / "evidence.txt").write_text(QUOTE + "\n", encoding="utf-8")
            output = root / "output"
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            init = subprocess.run([sys.executable, str(SCRIPT), "init", "--case", str(case_path), "--output-dir", str(output)], capture_output=True, text=True, env=env)
            self.assertEqual(init.returncode, 0, init.stderr)
            cmd = [sys.executable, str(SCRIPT), "finalize", "--case", str(case_path), "--review", str(review_path), "--output-dir", str(output)]
            if input_root:
                cmd += ["--input-root", str(root)]
            proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
            result = json.loads((output / "result.json").read_text(encoding="utf-8"))
            calc = json.loads((output / "calculations.json").read_text(encoding="utf-8")) if (output / "calculations.json").exists() else None
            schedule = []
            if (output / "schedule.csv").exists():
                with (output / "schedule.csv").open(encoding="utf-8", newline="") as handle:
                    schedule = list(csv.DictReader(handle))
            if twice and proc.returncode == 0:
                before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir() if p.is_file()}
                again = subprocess.run(cmd, capture_output=True, text=True, env=env)
                self.assertEqual(again.returncode, 0, again.stderr)
                after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir() if p.is_file()}
                self.assertEqual(before, after)
            return proc, result, calc, schedule

    def assert_codes(self, result, expected):
        codes = {issue["code"] for assessment in result["version_assessments"] for issue in assessment["issues"]}
        self.assertTrue(expected <= codes, (expected, codes))

    def test_known_sample_shortage_survives_unknown_consumable(self):
        data = review()
        data["versions"][0]["samples"][0]["available_samples"]["value"] = "0"
        data["versions"][0]["samples"][0]["available_consumable"] = None
        proc, result, _, _ = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["version_assessments"][0]["feasibility"], "infeasible")
        self.assert_codes(result, {"sample_hard_shortage", "sample_quantity_unknown"})

    def test_unknown_on_hand_is_not_zero(self):
        data = review()
        data["versions"][0]["materials"][0]["supplies"][0]["value"] = None
        proc, result, calc, _ = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotEqual(result["version_assessments"][0]["feasibility"], "infeasible")
        self.assertIsNone(calc["versions"][0]["materials"][0]["gap_before_purchase"])
        self.assert_codes(result, {"material_supply_unknown"})

    def test_unknown_purchase_cannot_prove_residual_shortage(self):
        data = review()
        material = data["versions"][0]["materials"][0]
        material["demand"]["value"] = "5"
        material["supplies"][0]["value"] = "0"
        material["supplies"][2]["value"] = None
        proc, result, calc, _ = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotEqual(result["version_assessments"][0]["feasibility"], "infeasible")
        self.assertIsNone(calc["versions"][0]["materials"][0]["gap_after_purchase"])
        self.assert_codes(result, {"material_supply_unknown"})

    def test_negative_material_quantity_is_validation_error(self):
        data = review()
        data["versions"][0]["materials"][0]["demand"]["value"] = "-1"
        proc, result, _, _ = self.run_cli(case(), data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(result["status"], "partial")
        self.assertIn("negative", result.get("error", result.get("_error", "")).lower())

    def test_attrition_and_technical_replicates_are_recomputed(self):
        data = review()
        sample = data["versions"][0]["samples"][0]
        sample.pop("reserve_rate")
        sample.update({"attrition_rate": "0.25", "technical_replicates": 3,
                       "available_samples": {"value": "11", "unit": "sample"},
                       "available_consumable": {"value": "66", "unit": "mL"}})
        proc, result, calc, _ = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        row = calc["versions"][0]["samples"][0]
        self.assertEqual(row["required_samples_ceiling"], "11")
        self.assertEqual(row["consumable_required"], "66")
        self.assertEqual(result["version_assessments"][0]["feasibility"], "feasible")

    def test_reserve_and_attrition_are_mutually_exclusive(self):
        data = review()
        data["versions"][0]["samples"][0]["attrition_rate"] = "0.1"
        proc, result, _, _ = self.run_cli(case(), data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("mutually exclusive", result.get("error", result.get("_error", "")))

    def test_known_cost_lower_bound_can_prove_overrun(self):
        data = review()
        costs = data["versions"][0]["costs"]
        costs[0]["quantity"], costs[0]["unit_price"] = "12", "10"
        costs.append({"id": "missing", "quantity": None, "unit_price": "5", "fixed_cost": "0", "currency": "USD"})
        proc, result, calc, _ = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["version_assessments"][0]["feasibility"], "infeasible")
        self.assert_codes(result, {"budget_exceeded", "cost_missing"})
        self.assertEqual(calc["versions"][0]["costs"]["budget_remaining_lower_bound"], "-20")

    def test_missing_budget_keeps_known_cost_total(self):
        data = review()
        data["versions"][0]["budget"] = None
        proc, result, calc, _ = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(calc["versions"][0]["costs"]["total"], "20")
        self.assertIsNone(calc["versions"][0]["costs"]["budget_remaining"])
        self.assert_codes(result, {"budget_missing"})

    def test_selection_skips_infeasible_even_when_cost_priority_is_first(self):
        bad, good = version("A-bad"), version("B-good")
        bad["parameters"][0]["proposed_value"] = "99"
        bad["costs"][0]["unit_price"] = "0"
        good["costs"][0]["unit_price"] = "10"
        case_value = case()
        case_value["comparison_priority"] = ["cost", "feasibility", "version_id"]
        proc, result, _, _ = self.run_cli(case_value, review([bad, good]))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["selected_version"], "B-good")
        self.assertEqual(result["comparison"]["ordered_versions"], ["A-bad", "B-good"])

    def test_all_unstartable_versions_select_null(self):
        bad = version("A-bad")
        bad["parameters"][0]["proposed_value"] = "99"
        proc, result, _, _ = self.run_cli(case(), review([bad]))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIsNone(result["selected_version"])

    def test_verified_citation_and_sha256(self):
        proc, result, _, _ = self.run_cli(case(), review(), input_root=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["sources"][0]["path"], "evidence.txt")
        self.assertEqual(len(result["sources"][0]["sha256"]), 64)

    def test_quote_mismatch_is_validation_error(self):
        data = review()
        data["sources"][0]["quote"] = "This quote is absent."
        proc, result, _, _ = self.run_cli(case(), data, input_root=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(result["status"], "partial")
        self.assertIn("quote", result.get("error", result.get("_error", "")).lower())

    def test_recursive_contract_missing_path_is_partial(self):
        contract = {"properties": {"review": {"type": "object", "properties": {
            "rows": {"type": "array", "items": {"type": "object", "properties": {
                "ratio": {"type": "number"}}, "required": ["ratio"]}}
        }, "required": ["rows"]}}, "required": ["review"]}
        data = review()
        data["contract_results"] = {"review": {"rows": [{}]}}
        proc, result, _, _ = self.run_cli(case(contract), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["status"], "partial")
        self.assertIn("contract_results.review.rows[0].ratio", result["missing_contract_fields"])

    def test_explicit_contract_value_is_not_overwritten(self):
        contract = {"properties": {"custom": {"type": "string"}}, "required": ["custom"]}
        data = review()
        data["contract_results"] = {"custom": "explicit synthetic value"}
        proc, result, _, _ = self.run_cli(case(contract), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["custom"], "explicit synthetic value")

    def test_zero_duration_does_not_require_unknown_calendar(self):
        data = review()
        data["versions"][0]["resources"][0]["availability_windows"] = None
        data["versions"][0]["steps"][0]["duration_hours"] = "0"
        proc, result, calc, _ = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(calc["versions"][0]["schedule"][0]["start_hours"], "0")
        self.assertEqual(result["version_assessments"][0]["schedule_status"], "scheduled")

    def test_resource_release_floor_is_scheduled(self):
        data = review()
        data["versions"][0]["resources"][0].update({"status": "purchase", "available_from_hours": "5"})
        proc, result, calc, schedule = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(calc["versions"][0]["schedule"][0]["start_hours"], "5")
        self.assertEqual(schedule[0]["start_hours"], "5")
        self.assertIn("resource_calendar_or_capacity:R1", schedule[0]["wait_reasons"])

    def test_material_purchase_lead_time_delays_consuming_step(self):
        data = review()
        material = data["versions"][0]["materials"][0]
        material["demand"]["value"] = "5"
        material["supplies"][0]["value"] = "0"
        material["supplies"][2].update({"value": "5", "lead_time_hours": "5"})
        proc, result, calc, schedule = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(calc["versions"][0]["schedule"][0]["start_hours"], "5")
        self.assertEqual(schedule[0]["start_hours"], "5")
        self.assertIn("material_availability:reagent", schedule[0]["wait_reasons"])

    def test_unneeded_purchase_does_not_delay_step(self):
        data = review()
        material = data["versions"][0]["materials"][0]
        material["supplies"][2].update({"value": "5", "lead_time_hours": "5"})
        proc, result, calc, schedule = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(calc["versions"][0]["schedule"][0]["start_hours"], "0")
        self.assertEqual(schedule[0]["start_hours"], "0")
        self.assertNotIn("material_availability:reagent", schedule[0]["wait_reasons"])

    def test_material_required_by_is_checked_against_actual_start(self):
        data = review()
        material = data["versions"][0]["materials"][0]
        material["required_by_hours"] = "1"
        data["versions"][0]["resources"][0]["booked_intervals"] = [["0", "5"]]
        proc, result, calc, schedule = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(schedule[0]["start_hours"], "5")
        self.assertEqual(result["version_assessments"][0]["feasibility"], "infeasible")
        self.assert_codes(result, {"material_required_by_missed"})

    def test_unlinked_purchase_timing_remains_condition(self):
        data = review()
        material = data["versions"][0]["materials"][0]
        material["demand"]["value"] = "5"
        material["supplies"][0]["value"] = "0"
        material["supplies"][2].update({"value": "5", "lead_time_hours": "5"})
        material.pop("required_for_steps")
        proc, result, _, _ = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assert_codes(result, {"material_step_link_unknown"})

    def test_text_only_qualitative_evidence_is_unverified_condition(self):
        data = review()
        data["versions"][0]["qualitative_review"]["controls"][0]["evidence"] = "unlocated narrative"
        proc, result, _, _ = self.run_cli(case(), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assert_codes(result, {"qualitative_evidence_unverified"})
        self.assertEqual(result["version_assessments"][0]["qualitative_coverage"]["controls"]["verified_evidence"], 0)

    def test_duplicate_case_roster_ids_are_rejected(self):
        case_value = case()
        case_value["versions"] = ["V1", "V1"]
        proc, result, _, _ = self.run_cli(case_value, review())
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("duplicate", result.get("error", result.get("_error", "")).lower())

    def test_invalid_manual_severity_is_rejected(self):
        data = review()
        data["versions"][0]["corrections"] = [{
            "action": "Fix", "owner": "owner", "acceptance_criterion": "checked",
            "due_hours": None, "severity": "warning",
        }]
        proc, result, _, _ = self.run_cli(case(), data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("severity", result.get("error", result.get("_error", "")))

    def test_citation_root_escape_is_rejected(self):
        data = review()
        data["sources"][0]["path"] = "../outside.txt"
        proc, result, _, _ = self.run_cli(case(), data, input_root=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("outside", result.get("error", result.get("_error", "")))

    def test_nullable_contract_null_is_success(self):
        contract = {"properties": {"optional": {"type": ["string", "null"]}}, "required": ["optional"]}
        data = review()
        data["contract_results"] = {"optional": None}
        proc, result, _, _ = self.run_cli(case(contract), data)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["status"], "success")
        self.assertIsNone(result["optional"])

    def test_wrong_contract_enum_is_rejected(self):
        contract = {"properties": {"verdict": {"type": "string", "enum": ["pass", "fail"]}}, "required": ["verdict"]}
        data = review()
        data["contract_results"] = {"verdict": "maybe"}
        proc, result, _, _ = self.run_cli(case(contract), data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("enum", result.get("error", result.get("_error", "")))

    def test_negative_sample_quantity_is_rejected(self):
        data = review()
        data["versions"][0]["samples"][0]["available_samples"]["value"] = "-1"
        proc, result, _, _ = self.run_cli(case(), data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("negative", result.get("error", result.get("_error", "")).lower())

    def test_repeat_run_is_byte_deterministic(self):
        self.run_cli(case(), review(), input_root=True, twice=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
