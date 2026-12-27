#!/usr/bin/env python3
"""Generate original synthetic charts and exercise the real R2 runtime boundaries."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


SKILL = Path(__file__).resolve().parents[1]
ROOT_ENTRY = SKILL / "digitize.py"
NESTED_ENTRY = SKILL / "scripts/digitize.py"


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def axes(xmax: float, ymin: float, ymax: float, log_y: bool = False) -> tuple[dict, dict]:
    yticks = [0.1, 1, 10, 100] if log_y else [round(ymin + index * (ymax - ymin) / 5, 6) for index in range(6)]
    return ({"label": "Time (h)", "scale": "linear", "min": 0, "max": xmax, "ticks": [round(index * xmax / 5, 6) for index in range(6)]},
            {"label": "Response", "scale": "log" if log_y else "linear", "min": ymin, "max": ymax, "ticks": yticks})


def render(case_dir: Path, name: str, x_axis: dict, y_axis: dict, series: list[dict],
           draw_data, suffix: str = ".png", jpeg_quality: int = 90) -> dict:
    case_dir.mkdir(parents=True, exist_ok=True)
    image_path = case_dir / ("chart" + suffix)
    meta = {"case_id": "r2-" + name, "x_axis": x_axis, "y_axis": y_axis, "series": series}
    contract = {"type": "object", "properties": {
        "case_id": {"type": "string"}, "status": {"type": "string"},
        "data_csv": {"type": "string"}, "figure_svg": {"type": "string"}},
        "required": ["case_id", "status", "data_csv", "figure_svg"]}
    case = {"case_id": meta["case_id"], "image": image_path.name, "meta": "meta.json", "output_contract": contract}
    dump(case_dir / "meta.json", meta)
    dump(case_dir / "case.json", case)
    img = Image.new("RGB", (640, 480), "white")
    draw = ImageDraw.Draw(img)
    left, top, right, bottom = 80, 40, 600, 420
    draw.rectangle((left, top, right, bottom), outline="#333333", width=2)

    def xp(value: float) -> float:
        return left + value / x_axis["max"] * (right - left)

    def yp(value: float) -> float:
        if y_axis["scale"] == "log":
            fraction = (math.log10(value) - math.log10(y_axis["min"])) / (math.log10(y_axis["max"]) - math.log10(y_axis["min"]))
        else:
            fraction = (value - y_axis["min"]) / (y_axis["max"] - y_axis["min"])
        return bottom - fraction * (bottom - top)

    for value in x_axis["ticks"]:
        x = xp(value)
        draw.line((x, bottom, x, bottom + 7), fill="#333333")
        draw.text((x - 4, bottom + 10), format(value, ".3g"), fill="#333333")
    for value in y_axis["ticks"]:
        y = yp(value)
        draw.line((left - 7, y, left, y), fill="#333333")
        draw.text((left - 28, y - 5), format(value, ".3g"), fill="#333333")
    draw.text((10, 15), y_axis["label"], fill="#333333")
    draw.text((550, 450), x_axis["label"], fill="#333333")
    truth = draw_data(draw, xp, yp, left, top, right, bottom)
    if suffix.lower() in (".jpg", ".jpeg"):
        img.save(image_path, quality=jpeg_quality, subsampling=0)
    else:
        img.save(image_path)
    dump(case_dir / "truth.json", truth)
    return {"case": case, "truth": truth, "image": image_path, "meta": case_dir / "meta.json", "dir": case_dir}


def make_linear(root: Path, name: str = "linear") -> dict:
    xa, ya = axes(10, 0, 10)
    series = [{"name": "signal", "color": "#0072B2", "type": "line"},
              {"name": "reference", "color": "#D55E00", "type": "line", "linestyle": "--"}]
    def draw_data(draw, xp, yp, left, top, right, bottom):
        x = np.linspace(0, 10, 201)
        truth = {}
        for spec, values in zip(series, (2 + 0.4 * x, 7 - 0.25 * x)):
            points = [(float(a), float(b)) for a, b in zip(x, values)]
            truth[spec["name"]] = points
            if spec.get("linestyle") == "--":
                for index in range(0, len(x) - 4, 10):
                    draw.line([(xp(float(x[i])), yp(float(values[i]))) for i in range(index, index + 5)], fill=spec["color"], width=3)
            else:
                draw.line([(xp(float(a)), yp(float(b))) for a, b in zip(x, values)], fill=spec["color"], width=3)
        return truth
    return render(root / name, name, xa, ya, series, draw_data)


def make_log(root: Path) -> dict:
    xa, ya = axes(10, 0.1, 100, True)
    series = [{"name": "decay", "color": "#009E73", "type": "line"}]
    def draw_data(draw, xp, yp, left, top, right, bottom):
        x = np.linspace(0, 10, 151)
        y = 10 ** (1.0 - 0.12 * x)
        points = [(float(a), float(b)) for a, b in zip(x, y)]
        draw.line([(xp(a), yp(b)) for a, b in points], fill="#009E73", width=3)
        return {"decay": points}
    return render(root / "log", "log", xa, ya, series, draw_data)


def make_normalized(root: Path) -> dict:
    xa, ya = axes(6, 0, 1)
    ya["scale"] = "normalized"
    series = [{"name": "fraction", "color": "#CC79A7", "type": "line"}]
    def draw_data(draw, xp, yp, left, top, right, bottom):
        x = np.linspace(0, 6, 121)
        y = 0.15 + 0.6 * x / 6
        points = [(float(a), float(b)) for a, b in zip(x, y)]
        draw.line([(xp(a), yp(b)) for a, b in points], fill="#CC79A7", width=3)
        return {"fraction": points}
    return render(root / "normalized", "normalized", xa, ya, series, draw_data)


def make_bars(root: Path) -> dict:
    xa = {"label": "Group", "scale": "linear", "min": 0, "max": 6, "ticks": [0, 1, 2, 3, 4, 5, 6]}
    ya = {"label": "Change", "scale": "linear", "min": -5, "max": 10, "ticks": [-5, -2, 0, 2, 5, 8, 10]}
    series = [{"name": "delta", "color": "#E69F00", "type": "bar", "baseline": 0}]
    truth = [{"x": 1.0, "y": 6.0}, {"x": 2.0, "y": -3.0}, {"x": 3.0, "y": 8.0}, {"x": 4.0, "y": -1.5}]
    def draw_data(draw, xp, yp, left, top, right, bottom):
        for item in truth:
            center, value = xp(item["x"]), yp(item["y"])
            baseline = yp(0)
            draw.rectangle((center - 22, min(baseline, value), center + 22, max(baseline, value)), fill="#E69F00")
        return {"delta": [[item["x"], item["y"]] for item in truth]}
    return render(root / "bars", "bars", xa, ya, series, draw_data)


def make_jpeg(root: Path) -> dict:
    xa, ya = axes(8, 0, 5)
    series = [{"name": "jpeg", "color": "#56B4E9", "type": "line", "marker": "o"}]
    def draw_data(draw, xp, yp, left, top, right, bottom):
        x = np.linspace(0, 8, 81)
        y = 1 + 0.35 * x
        points = [(float(a), float(b)) for a, b in zip(x, y)]
        draw.line([(xp(a), yp(b)) for a, b in points], fill="#56B4E9", width=3)
        for a, b in points[::10]:
            px, py = xp(a), yp(b)
            draw.ellipse((px - 3, py - 3, px + 3, py + 3), fill="#56B4E9")
        return {"jpeg": points}
    return render(root / "jpeg", "jpeg", xa, ya, series, draw_data, suffix=".jpg", jpeg_quality=88)


def make_reviewed(root: Path) -> dict:
    case = make_linear(root, name="reviewed")
    # A legend-like mark must not become data. Automatic calibration remains usable,
    # but the reviewed file is authoritative and must be recorded in provenance.
    image = Image.open(case["image"])
    draw = ImageDraw.Draw(image)
    draw.line((430, 60, 470, 60), fill="#0072B2", width=4)
    draw.text((475, 55), "signal", fill="#0072B2")
    image.save(case["image"])
    dump(case["dir"] / "truth.json", case["truth"])
    reviewed = {"image_sha256": hashlib.sha256(case["image"].read_bytes()).hexdigest(),
                "plot_box": [80, 40, 600, 420],
                "x_ticks": [[0, 80], [5, 340], [10, 600]],
                "y_ticks": [[0, 420], [5, 230], [10, 40]],
                "legend_boxes": [[420, 45, 580, 85]]}
    dump(case["dir"] / "calibration.reviewed.json", reviewed)
    return case


def run(command: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(command, text=True, capture_output=True, check=False, env=env)


def read_rows(path: Path) -> dict[str, list[tuple[float, float]]]:
    rows = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == ["series", "x", "y"], reader.fieldnames
        for row in reader:
            rows[row["series"]].append((float(row["x"]), float(row["y"])))
    return rows


def interpolate(x: float, points: list[list[float]], log_y: bool) -> float:
    array = np.array(points, dtype=float)
    order = np.argsort(array[:, 0])
    array = array[order]
    if log_y:
        return float(10 ** np.interp(x, array[:, 0], np.log10(array[:, 1])))
    return float(np.interp(x, array[:, 0], array[:, 1]))


def score(case: dict, output: Path) -> dict:
    rows = read_rows(output / "data.csv")
    meta = json.loads(case["meta"].read_text())
    result = json.loads((output / "result.json").read_text())
    assert result["case_id"] == case["case"]["case_id"], result
    assert result["status"] == "complete", result
    metrics = {}
    for spec in meta["series"]:
        name = spec["name"]
        observed = sorted(rows.get(name, []))
        assert observed, (name, result)
        truth = case["truth"][name]
        if spec["type"] == "line":
            ox = np.array([item[0] for item in observed])
            oy = np.array([item[1] for item in observed])
            expected = np.array([interpolate(float(x), truth, meta["y_axis"]["scale"] == "log") for x in ox])
            if meta["y_axis"]["scale"] == "log":
                errors = np.abs(np.log10(oy) - np.log10(expected))
            else:
                span = meta["y_axis"]["max"] - meta["y_axis"]["min"]
                errors = np.abs(oy - expected) / span
            p95 = float(np.quantile(errors, 0.95))
            assert p95 < 0.035, (name, p95)
            metrics[name] = {"rows": len(observed), "p95_error": p95}
        else:
            assert len(observed) == len(truth), (name, observed, truth)
            max_x = max(abs(x - min(truth, key=lambda point: abs(point[0] - x))[0]) for x, _ in observed)
            max_y = max(abs(y - min(truth, key=lambda point: abs(point[0] - x))[1]) for x, y in observed)
            assert max_x < 0.08 and max_y < 0.35, (max_x, max_y)
            metrics[name] = {"rows": len(observed), "max_x_error": max_x, "max_y_error": max_y}
    audit = run([sys.executable, str(SKILL / "scripts/audit_output.py"), str(output)])
    assert audit.returncode == 0, audit.stdout + audit.stderr
    root = ET.parse(output / "figure.svg").getroot()
    tags = [node.tag.rsplit("}", 1)[-1] for node in root.iter()]
    assert "image" not in tags and "text" in tags
    assert "path" in tags or spec["type"] == "bar"
    return metrics


def main() -> int:
    work = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path("/tmp/c429b75d-r2-self-check")
    if work.exists():
        raise SystemExit(f"choose a new work directory; refusing to remove {work}")
    inputs = work / "inputs"
    outputs = work / "outputs"
    inputs.mkdir(parents=True)
    cases = [make_linear(inputs), make_log(inputs), make_normalized(inputs), make_bars(inputs),
             make_jpeg(inputs), make_reviewed(inputs)]
    records = []
    for index, case in enumerate(cases):
        name = case["case"]["case_id"]
        output = outputs / name
        command = [sys.executable, str(ROOT_ENTRY if index % 2 == 0 else NESTED_ENTRY),
                   str(case["image"]), str(case["meta"]), str(output)]
        completed = run(command)
        assert completed.returncode == 0, (name, completed.returncode, completed.stdout, completed.stderr)
        metrics = score(case, output)
        records.append({"case": name, "entry": str(Path(command[2]).parent), "metrics": metrics, "status": "passed"})

    # Reviewed calibration must win over automatic frame and be named in provenance.
    reviewed_result = json.loads((outputs / "r2-reviewed" / "calibration.json").read_text())
    # make_reviewed currently shares the linear case id; rerun explicitly for distinct provenance check.
    reviewed_case = cases[-1]
    reviewed_out = outputs / "reviewed-explicit"
    env = dict(os.environ, DIGITIZE_CALIBRATION=str(reviewed_case["dir"] / "calibration.reviewed.json"))
    completed = run([sys.executable, str(ROOT_ENTRY), str(reviewed_case["image"]), str(reviewed_case["meta"]), str(reviewed_out)], env=env)
    assert completed.returncode == 0, completed.stderr
    calibration = json.loads((reviewed_out / "calibration.json").read_text())
    assert calibration["provenance"]["source"] == "reviewed", calibration
    records.append({"case": "reviewed-calibration", "status": "passed", "source": calibration["provenance"]["source"]})

    # Platform adapter: real /input-style case discovery and early/final result.
    platform_out = outputs / "platform"
    completed = run([sys.executable, str(SKILL / "scripts/run_case.py"), "--case", str(cases[0]["dir"] / "case.json"),
                     "--input-dir", str(cases[0]["dir"]), "--work", str(work / "platform-work"), "--out", str(platform_out)])
    assert completed.returncode == 0, completed.stderr
    assert json.loads((platform_out / "result.json").read_text())["case_id"] == cases[0]["case"]["case_id"]
    score(cases[0], platform_out)
    records.append({"case": "platform-adapter", "status": "passed"})

    # calibrate.py produces suggestions, never a claim of visual review.
    suggestion = work / "calibration.auto.json"
    completed = run([sys.executable, str(SKILL / "scripts/calibrate.py"), str(cases[0]["image"]), str(cases[0]["meta"]), str(suggestion)])
    assert completed.returncode == 0, completed.stderr
    assert json.loads(suggestion.read_text())["visual_review_required"] is True
    records.append({"case": "calibration-suggestion", "status": "passed"})

    # Contract shapes seen across platform cases: required list, fields map and strict schema.
    sys.path.insert(0, str(SKILL / "scripts"))
    import digitize as contract_module
    required_only = contract_module.default_result({"case_id": "required-only", "output_contract": {
        "required": ["case_id", "status", "data_csv", "figure_svg"]}}, "complete")
    assert all(required_only[key] for key in ("case_id", "status", "data_csv", "figure_svg"))
    fields_map = contract_module.default_result({"case_id": "fields-map", "output_contract": {
        "fields": {"case_id": "string", "status": "string", "data_csv": "string", "figure_svg": "string"}}}, "complete")
    assert fields_map["case_id"] == "fields-map" and fields_map["figure_svg"] == "figure.svg"
    strict = contract_module.default_result({"case_id": "strict", "output_contract": {
        "type": "object", "additionalProperties": False,
        "properties": {"case_id": {"type": "string"}, "status": {"type": "string"}},
        "required": ["case_id", "status"]}}, "complete")
    assert set(strict) == {"case_id", "status"}, strict
    records.append({"case": "contract-shape-variants", "status": "passed"})

    # A standalone output_contract.json is discovered even when case.json has no contract.
    separate_dir = inputs / "separate-contract"
    shutil.copytree(cases[0]["dir"], separate_dir)
    separate_case = json.loads((separate_dir / "case.json").read_text())
    contract = separate_case.pop("output_contract")
    dump(separate_dir / "case.json", separate_case)
    dump(separate_dir / "output_contract.json", contract)
    separate_out = outputs / "separate-contract"
    completed = run([sys.executable, str(ROOT_ENTRY), str(separate_dir / "chart.png"), str(separate_dir / "meta.json"), str(separate_out)])
    assert completed.returncode == 0, completed.stderr
    assert json.loads((separate_out / "result.json").read_text())["data_csv"] == "data.csv"
    records.append({"case": "separate-output-contract", "status": "passed"})

    # Indistinguishable same-color series must not be silently reported as two complete recoveries.
    same_color_dir = inputs / "same-color"
    shutil.copytree(cases[0]["dir"], same_color_dir)
    same_meta = json.loads((same_color_dir / "meta.json").read_text())
    same_meta["series"][1]["color"] = same_meta["series"][0]["color"]
    dump(same_color_dir / "meta.json", same_meta)
    same_color_out = outputs / "same-color"
    completed = run([sys.executable, str(ROOT_ENTRY), str(same_color_dir / "chart.png"), str(same_color_dir / "meta.json"), str(same_color_out)])
    assert completed.returncode == 2, completed.stderr
    same_rows = read_rows(same_color_out / "data.csv")
    assert same_rows.get("signal") and not same_rows.get("reference")
    assert json.loads((same_color_out / "result.json").read_text())["status"] == "partial"
    records.append({"case": "same-color-honest-partial", "status": "passed"})

    # Unknown required field must stay partial rather than receiving a fabricated value.
    unknown_dir = inputs / "unknown-contract"
    shutil.copytree(cases[0]["dir"], unknown_dir)
    case = json.loads((unknown_dir / "case.json").read_text())
    case["output_contract"]["properties"]["unprovided_measurement"] = {"type": "string"}
    case["output_contract"]["required"].append("unprovided_measurement")
    dump(unknown_dir / "case.json", case)
    unknown_out = outputs / "unknown-contract"
    completed = run([sys.executable, str(ROOT_ENTRY), str(unknown_dir / "chart.png"), str(unknown_dir / "meta.json"), str(unknown_out)])
    assert completed.returncode == 2, completed.stderr
    unknown_result = json.loads((unknown_out / "result.json").read_text())
    assert unknown_result["status"] == "partial" and unknown_result["unprovided_measurement"] is None
    records.append({"case": "unknown-required-honest-partial", "status": "passed"})

    # Agent-supplied real values can satisfy an otherwise unknown required field.
    supplied = work / "result_fields.json"
    dump(supplied, {"unprovided_measurement": "not applicable: no such measurement exists in this case"})
    completed = run([sys.executable, str(SKILL / "scripts/finalize_result.py"), str(unknown_dir / "case.json"),
                     str(unknown_out), "--fields", str(supplied), "--status", "complete"])
    assert completed.returncode == 0, completed.stderr
    assert json.loads((unknown_out / "result.json").read_text())["status"] == "complete"
    records.append({"case": "agent-finalize-required-fields", "status": "passed"})

    # A stale reviewed calibration is fatal and cannot silently process a different image.
    stale_dir = inputs / "stale-calibration"
    shutil.copytree(cases[0]["dir"], stale_dir)
    stale = json.loads((stale_dir / "calibration.reviewed.json").read_text()) if (stale_dir / "calibration.reviewed.json").exists() else {
        "image_sha256": "0" * 64, "plot_box": [80, 40, 600, 420]}
    dump(stale_dir / "calibration.reviewed.json", stale)
    stale_out = outputs / "stale-calibration"
    completed = run([sys.executable, str(ROOT_ENTRY), str(stale_dir / "chart.png"), str(stale_dir / "meta.json"), str(stale_out)])
    assert completed.returncode == 3, completed.stderr
    assert json.loads((stale_out / "result.json").read_text())["status"] == "failed"
    records.append({"case": "stale-calibration-fatal", "status": "passed"})

    # Missing input still produces a contract-shaped failed result.
    failed_out = outputs / "missing-input"
    completed = run([sys.executable, str(ROOT_ENTRY), str(inputs / "missing.png"), str(cases[0]["meta"]), str(failed_out)])
    assert completed.returncode == 3
    assert json.loads((failed_out / "result.json").read_text())["status"] == "failed"
    records.append({"case": "fatal-checkpoint", "status": "passed"})

    report = {"status": "passed", "passed": len(records), "total": len(records), "records": records}
    dump(work / "regression-report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
