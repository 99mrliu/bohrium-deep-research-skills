from __future__ import annotations

import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL))

from battery_core import InputError, identify_columns, load_request, parse_battery_csv, validate_request  # noqa: E402


def request(**updates):
    value = {
        "active_mass": 2.0,
        "active_mass_unit": "mg",
        "cycles": [1, 2, 3, 99],
        "retention_base_cycle": 1,
        "retention_of": "discharge",
        "coulombic_efficiency": "discharge/charge",
        "width_cm": 8.3,
        "case_id": "synthetic-battery-001",
    }
    value.update(updates)
    return value


def write_case(directory: Path, fields, rows, req=None):
    directory.mkdir(parents=True, exist_ok=True)
    data = directory / "data.csv"
    config = directory / "request.json"
    with data.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        writer.writerows(rows)
    config.write_text(json.dumps(req or request(), ensure_ascii=False), encoding="utf-8")
    return data, config


def run_cli(data: Path, config: Path, output: Path):
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SKILL / "plot_cycles.py"), str(data), str(config), str(output)],
        text=True,
        capture_output=True,
    )


class BatteryPlotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="battery-plot-test-")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_cc_cv_join_units_and_missing_halves(self):
        fields = ["工步状态", "Cycle_Index", "Step ID", "电压[mV]", "电流[A]", "容量/mA.h"]
        rows = [
            ["静置", 1, 1, 3200, 0, 0],
            ["恒流充电", 1, 2, 3000, 0.1, 0],
            ["恒流充电", 1, 2, 3200, 0.1, 1],
            ["恒流充电", 1, 2, 3400, 0.1, 2],
            ["恒压充电", 1, 3, 3400, 0.05, 0],
            ["恒压充电", 1, 3, 3600, 0.05, 2],
            ["静置", 1, 4, 3600, 0, 0],
            ["恒流放电", 1, 5, 3600, 0.1, 0],
            ["恒流放电", 1, 5, 3000, 0.1, 3.6],
            ["静置", 2, 1, 3200, 0, 0],
            ["恒流放电", 2, 2, 3300, 0.1, 0],
            ["恒流放电", 2, 2, 3000, 0.1, 1.8],
            ["恒流充电", 3, 1, 3000, 0.1, 0],
            ["恒流充电", 3, 1, 3400, 0.1, 2],
        ]
        data, config = write_case(self.root / "in", fields, rows)
        parsed = parse_battery_csv(data, load_request(config))
        metrics = {item.cycle: item for item in parsed.metrics}
        self.assertAlmostEqual(metrics[1].charge_mah_g, 2000.0)
        self.assertAlmostEqual(metrics[1].discharge_mah_g, 1800.0)
        self.assertAlmostEqual(metrics[1].retention_pct, 100.0)
        self.assertAlmostEqual(metrics[1].coulombic_efficiency_pct, 90.0)
        self.assertIsNone(metrics[2].charge_mah_g)
        self.assertAlmostEqual(metrics[2].retention_pct, 50.0)
        self.assertIsNone(metrics[2].coulombic_efficiency_pct)
        self.assertIsNone(metrics[3].retention_pct)
        charge = parsed.curves[1]["charge"]
        self.assertEqual(charge.capacity_mah[0], 0.0)
        self.assertEqual(charge.capacity_mah[-1], 4.0)
        self.assertEqual(len(charge.capacity_mah), len(set(charge.capacity_mah)))

    def test_dual_capacity_ah_grams_and_reverse_definitions(self):
        fields = ["Cycle", "Step Type", "Voltage[V]", "Charge Capacity[Ah]", "Discharge Capacity[mAh]"]
        rows = [
            [1, "Charge", 3.0, 0.000, 0],
            [1, "Charge", 4.0, 0.004, 0],
            [1, "Discharge", 4.0, 0.004, 0],
            [1, "Discharge", 3.0, 0.004, 3.6],
            [2, "Charge", 3.0, 0.000, 0],
            [2, "Charge", 4.0, 0.003, 0],
            [2, "Discharge", 4.0, 0.003, 0],
            [2, "Discharge", 3.0, 0.003, 2.7],
        ]
        req = request(
            active_mass=0.002,
            active_mass_unit="g",
            cycles=[1, 2],
            retention_of="charge",
            coulombic_efficiency="charge/discharge",
        )
        data, config = write_case(self.root / "in", fields, rows, req)
        parsed = parse_battery_csv(data, load_request(config))
        first, second = parsed.metrics
        self.assertAlmostEqual(first.charge_mah_g, 2000.0)
        self.assertAlmostEqual(first.discharge_mah_g, 1800.0)
        self.assertAlmostEqual(first.coulombic_efficiency_pct, 2000.0 / 1800.0 * 100.0)
        self.assertAlmostEqual(second.retention_pct, 75.0)

    def test_current_only_signed_steps_and_missing_cycle(self):
        fields = ["cycle number", "Current(A)", "Voltage(V)", "Capacity(Ah)"]
        rows = [
            [1, 0.0, 3.5, 0.0],
            [1, 0.1, 3.0, 0.0],
            [1, 0.1, 4.0, 0.004],
            [1, 0.0, 4.0, 0.0],
            [1, -0.1, 4.0, 0.0],
            [1, -0.1, 3.0, 0.0036],
            [3, -0.1, 4.0, 0.0],
            [3, -0.1, 3.0, 0.0018],
        ]
        data, config = write_case(self.root / "in", fields, rows)
        parsed = parse_battery_csv(data, load_request(config))
        self.assertEqual(sorted(parsed.curves), [1, 3])
        self.assertAlmostEqual(parsed.metrics[0].charge_mah_g, 2000.0)
        self.assertAlmostEqual(parsed.metrics[0].discharge_mah_g, 1800.0)
        self.assertAlmostEqual(parsed.metrics[1].retention_pct, 50.0)
        self.assertIsNone(parsed.metrics[1].coulombic_efficiency_pct)

    def test_cli_svg_contract_and_skipped_cycle(self):
        fields = ["Cycle ID", "Step Type", "Voltage(V)", "Current(mA)", "Capacity(mAh)"]
        rows = [
            [1, "CC_Chg", 3.0, 1, 0], [1, "CV_Chg", 4.0, 0.5, 2],
            [1, "Rest", 4.0, 0, 0],
            [1, "CC_DChg", 4.0, -1, 0], [1, "CC_DChg", 3.0, -1, 2],
            [2, "Charge", 3.0, 1, 0], [2, "Charge", 4.0, 1, 2],
        ]
        data, config = write_case(self.root / "in", fields, rows)
        output = self.root / "out"
        proc = run_cli(data, config, output)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        for name in ("figure.svg", "figure.png", "metrics.json", "result.json"):
            self.assertTrue((output / name).is_file(), name)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "synthetic-battery-001")
        self.assertEqual(result["status"], "complete")
        root = ET.parse(output / "figure.svg").getroot()
        ids = {node.attrib.get("id") for node in root.iter()}
        self.assertTrue({"chg-1", "dchg-1", "chg-2", "cyclabel-1", "cyclabel-2", "retention", "ce"} <= ids)
        self.assertNotIn("dchg-2", ids)
        self.assertNotIn("cyclabel-99", ids)
        self.assertFalse(any(node.tag.endswith("image") for node in root.iter()))
        width_pt = float(root.attrib["width"].removesuffix("pt"))
        self.assertAlmostEqual(width_pt, 8.3 / 2.54 * 72, places=3)
        text_nodes = [node for node in root.iter() if node.tag.endswith("text")]
        self.assertTrue(text_nodes)
        self.assertTrue(any("Arial" in node.attrib.get("style", "") for node in text_nodes))

    def test_wide_figure_and_determinism(self):
        fields = ["Cycle_Index", "Step Type", "Voltage(V)", "Capacity(mAh)"]
        rows = [
            [1, "Charge", 3.0, 0], [1, "Charge", 4.0, 2],
            [1, "Discharge", 4.0, 0], [1, "Discharge", 3.0, 1.8],
        ]
        req = request(cycles=[1], width_cm=17.1)
        data, config = write_case(self.root / "in", fields, rows, req)
        out1, out2 = self.root / "out1", self.root / "out2"
        self.assertEqual(run_cli(data, config, out1).returncode, 0)
        self.assertEqual(run_cli(data, config, out2).returncode, 0)
        for name in ("figure.svg", "figure.png", "metrics.json", "result.json"):
            self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)
        root = ET.parse(out1 / "figure.svg").getroot()
        width_pt = float(root.attrib["width"].removesuffix("pt"))
        self.assertAlmostEqual(width_pt, 17.1 / 2.54 * 72, places=3)

    def test_dynamic_output_contract_and_declared_artifact_path(self):
        fields = ["Cycle", "Step Type", "Voltage(V)", "Capacity(mAh)"]
        rows = [
            [1, "Charge", 3.0, 0], [1, "Charge", 4.0, 2],
            [1, "Discharge", 4.0, 0], [1, "Discharge", 3.0, 1.8],
        ]
        contract = {
            "type": "object",
            "properties": {
                "case_id": {"type": "string"},
                "status": {"type": "string", "enum": ["complete", "partial", "failed"]},
                "complete": {"type": "boolean"},
                "errors": {"type": "array"},
                "figure_svg": {"type": "string", "path": "art/final.svg"},
                "metrics_json": {"type": "string"},
            },
            "required": ["case_id", "status", "complete", "errors", "figure_svg", "metrics_json"],
            "additionalProperties": False,
        }
        data, config = write_case(
            self.root / "in", fields, rows,
            request(case_id="strict-contract-001", output_contract=contract),
        )
        output = self.root / "out"
        proc = run_cli(data, config, output)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(set(result), set(contract["properties"]))
        self.assertEqual(result["case_id"], "strict-contract-001")
        self.assertIs(result["complete"], True)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["figure_svg"], "art/final.svg")
        self.assertEqual((output / "art/final.svg").read_bytes(), (output / "figure.svg").read_bytes())

    def test_unified_fields_contract_loaded_from_case_json(self):
        fields = ["Cycle", "Step Type", "Voltage(V)", "Capacity(mAh)"]
        rows = [
            [1, "Charge", 3.0, 0], [1, "Charge", 4.0, 2],
            [1, "Discharge", 4.0, 0], [1, "Discharge", 3.0, 1.8],
        ]
        req = request()
        req.pop("case_id")
        data, config = write_case(self.root / "in", fields, rows, req)
        (self.root / "in" / "case.json").write_text(json.dumps({
            "case_id": "unified-fields-001",
            "output_contract": {"fields": [
                {"name": "case_id", "type": "string"},
                {"name": "data_csv", "type": "string"},
                {"name": "figure_svg", "type": "string"},
                {"name": "status", "type": "string"},
            ]},
        }), encoding="utf-8")
        output = self.root / "out"
        proc = run_cli(data, config, output)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "unified-fields-001")
        self.assertEqual(result["data_csv"], "data.csv")
        self.assertEqual(result["figure_svg"], "figure.svg")
        self.assertEqual(result["status"], "complete")
        self.assertNotIn("fields", result)

    def test_required_fields_field_id_strict_keys_and_optional_null(self):
        fields = ["Cycle", "Step Type", "Voltage(V)", "Capacity(mAh)"]
        rows = [
            [1, "Charge", 3.0, 0], [1, "Charge", 4.0, 2],
            [1, "Discharge", 4.0, 0], [1, "Discharge", 3.0, 1.8],
        ]
        contract = {
            "required_fields": ["case_id", "status", "figure_svg"],
            "fields": {"data_csv": "input CSV path"},
            "properties": {
                "case_id": {"type": "string"},
                "status": {"type": "string"},
                "figure_svg": {"type": "string"},
            },
        }
        data, config = write_case(
            self.root / "in", fields, rows,
            request(case_id="required-fields-001", output_contract=contract),
        )
        output = self.root / "out"
        proc = run_cli(data, config, output)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertTrue({"case_id", "status", "figure_svg", "data_csv"} <= set(result))
        self.assertEqual(result["data_csv"], "data.csv")

        strict = {
            "fields": [
                {"field_id": "case_id", "type": "string"},
                {"field_id": "figure_svg", "type": "string"},
                {"field_id": "status", "type": "string"},
                {"name": "unavailable_note", "type": "string", "required": False},
            ],
            "additionalProperties": False,
        }
        data, config = write_case(
            self.root / "strict", fields, rows,
            request(case_id="strict-field-id-001", output_contract=strict),
        )
        strict_output = self.root / "strict-out"
        proc = run_cli(data, config, strict_output)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((strict_output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(set(result), {"case_id", "figure_svg", "status", "unavailable_note"})
        self.assertIsNone(result["unavailable_note"])
        self.assertEqual(result["status"], "complete")

    def test_all_invalid_csv_fails_with_result_json(self):
        fields = ["Cycle", "Step Type", "Voltage(V)", "Capacity(mAh)"]
        rows = [[1, "Charge", "bad", 0], [1, "Discharge", "", 1.0]]
        data, config = write_case(self.root / "in", fields, rows, request())
        output = self.root / "out"
        proc = run_cli(data, config, output)
        self.assertNotEqual(proc.returncode, 0)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")
        self.assertIs(result["complete"], False)
        self.assertTrue(result["errors"])
        self.assertFalse((output / "figure.svg").exists())

    def test_mixed_generic_and_phase_capacity_prefers_phase_columns(self):
        fields = [
            "Cycle", "Step Type", "Voltage(V)", "Capacity(Ah)",
            "Charge Capacity(Ah)", "Discharge Capacity(mAh)",
        ]
        rows = [
            [1, "Charge", 3.0, 9.0, 0.0, 0],
            [1, "Charge", 4.0, 9.0, 0.004, 0],
            [1, "Discharge", 4.0, 9.0, 0.004, 0],
            [1, "Discharge", 3.0, 9.0, 0.004, 3.6],
        ]
        data, config = write_case(self.root / "in", fields, rows, request())
        parsed = parse_battery_csv(data, load_request(config))
        self.assertAlmostEqual(parsed.metrics[0].charge_mah_g, 2000.0)
        self.assertAlmostEqual(parsed.metrics[0].discharge_mah_g, 1800.0)

    def test_unknown_explicit_units_are_rejected(self):
        with self.assertRaises(InputError):
            identify_columns(["Cycle", "Step Type", "Voltage(kV)", "Capacity(mAh)"])

    def test_invalid_requests_fail(self):
        with self.assertRaises(InputError):
            validate_request(request(active_mass_unit="kg"))
        with self.assertRaises(InputError):
            validate_request(request(coulombic_efficiency="charge/charge"))
        with self.assertRaises(InputError):
            validate_request(request(width_cm=10.0))
    def test_missing_base_half_yields_no_retention_points(self):
        fields = ["Cycle", "Step Type", "Voltage(V)", "Capacity(mAh)"]
        rows = [[1, "Discharge", 4.0, 0], [1, "Discharge", 3.0, 1.0]]
        data, config = write_case(
            self.root / "in", fields, rows, request(retention_of="charge")
        )
        parsed = parse_battery_csv(data, load_request(config))
        self.assertIsNone(parsed.metrics[0].retention_pct)
        self.assertIsNone(parsed.metrics[0].coulombic_efficiency_pct)


if __name__ == "__main__":
    unittest.main()
