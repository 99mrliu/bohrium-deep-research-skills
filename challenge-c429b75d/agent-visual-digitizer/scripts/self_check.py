#!/usr/bin/env python3
"""Pure-standard-library end-to-end regression for the Agent-review route."""
from __future__ import annotations

import argparse
import ast
import csv
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1]
ENTRY = SKILL / "digitize.py"
BOX = [80, 40, 600, 420]
SIZE = [640, 480]


def png_chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def write_png(path: Path, kind: str, y_scale: str = "linear") -> None:
    width, height = SIZE
    pixels = [[(255, 255, 255) for _ in range(width)] for _ in range(height)]

    def dot(x: int, y: int, color: tuple[int, int, int], thickness: int = 1) -> None:
        for dy in range(thickness):
            for dx in range(thickness):
                xx, yy = x + dx, y + dy
                if 0 <= xx < width and 0 <= yy < height:
                    pixels[yy][xx] = color

    for x in range(BOX[0], BOX[2] + 1):
        dot(x, BOX[1], (50, 50, 50))
        dot(x, BOX[3], (50, 50, 50))
    for y in range(BOX[1], BOX[3] + 1):
        dot(BOX[0], y, (50, 50, 50))
        dot(BOX[2], y, (50, 50, 50))

    def ypixel(value: float) -> float:
        if y_scale == "log":
            fraction = (math.log10(value) - math.log10(0.1)) / (math.log10(100) - math.log10(0.1))
        elif y_scale == "normalized":
            fraction = value
        else:
            fraction = value / 10.0
        return BOX[3] - fraction * (BOX[3] - BOX[1])

    blue = (0, 114, 178)
    orange = (213, 94, 0)
    if kind == "bar":
        for center, value in ((160, 2), (280, 5), (400, 3), (520, 7)):
            top = round(ypixel(value))
            for x in range(center - 24, center + 25):
                for y in range(top, BOX[3] + 1):
                    dot(x, y, blue)
        for center, value in ((220, 4), (340, 6), (460, 2)):
            top = round(ypixel(value))
            for x in range(center - 18, center + 19):
                for y in range(top, BOX[3] + 1):
                    dot(x, y, orange)
    else:
        for index in range(11):
            x = BOX[0] + index * 52
            y1 = round(ypixel(1 + index * 0.7))
            y2 = round(ypixel(2 + index * 0.5))
            dot(x, y1, blue, 2)
            if (index // 2) % 2 == 0:
                dot(x, y2, orange, 2)
            if index:
                prev_x = BOX[0] + (index - 1) * 52
                prev_y1 = round(ypixel(1 + (index - 1) * 0.7))
                prev_y2 = round(ypixel(2 + (index - 1) * 0.5))
                steps = x - prev_x
                for step in range(steps):
                    dot(prev_x + step, round(prev_y1 + (y1 - prev_y1) * step / steps), blue, 2)
                    if (index // 2) % 2 == 0:
                        dot(prev_x + step, round(prev_y2 + (y2 - prev_y2) * step / steps), orange, 2)
    raw = b"".join(b"\x00" + bytes(channel for pixel in row for channel in pixel) for row in pixels)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + png_chunk(b"IDAT", zlib.compress(raw, 9)) + png_chunk(b"IEND", b""))


def axis_meta(letter: str, y_scale: str) -> dict:
    if letter == "x":
        return {"label": "Time (h)", "scale": "linear", "min": 0, "max": 10, "ticks": [0, 2, 4, 6, 8, 10]}
    if y_scale == "log":
        return {"label": "Response", "scale": "log", "min": 0.1, "max": 100, "ticks": [0.1, 1, 10, 100]}
    if y_scale == "normalized":
        return {"label": "Relative response", "scale": "linear", "min": 0, "max": 1, "ticks": [0, 0.2, 0.4, 0.6, 0.8, 1]}
    return {"label": "Response", "scale": "linear", "min": 0, "max": 10, "ticks": [0, 2, 4, 6, 8, 10]}


def make_case(directory: Path, name: str, kind: str = "line", y_scale: str = "linear", direct: bool = False,
              strict_contract: bool = False) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    image = directory / "chart.png"
    meta_path = directory / "meta.json"
    write_png(image, kind, y_scale)
    x_axis = axis_meta("x", y_scale)
    y_axis = axis_meta("y", y_scale)
    meta = {
        "case_id": name,
        "title": f"Agent review regression: {name}",
        "x_axis": x_axis,
        "y_axis": y_axis,
        "series": [
            {"name": "signal", "color": "#0072B2", "type": kind},
            {"name": "reference", "color": "#D55E00", "type": kind, "linestyle": "--"},
        ],
    }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    if strict_contract:
        contract = {"type": "object", "properties": {"case_id": {"type": "string"}, "status": {"type": "string"},
                     "data_csv": {"type": "string"}, "figure_svg": {"type": "string"}},
                     "required": ["case_id", "status", "data_csv", "figure_svg"], "additionalProperties": False}
        (directory / "case.json").write_text(json.dumps({"case_id": name, "output_contract": contract}, indent=2) + "\n", encoding="utf-8")

    def ypixel(value: float) -> float:
        if y_scale == "log":
            fraction = (math.log10(value) - math.log10(0.1)) / (math.log10(100) - math.log10(0.1))
        elif y_scale == "normalized":
            fraction = value
        else:
            fraction = value / 10.0
        return BOX[3] - fraction * (BOX[3] - BOX[1])

    x_ticks = [{"value": value, "pixel": BOX[0] + value / 10 * (BOX[2] - BOX[0])} for value in x_axis["ticks"]]
    y_ticks = [{"value": value, "pixel": ypixel(value)} for value in y_axis["ticks"]]
    review = {
        "schema_version": 1,
        "image_sha256": __import__("hashlib").sha256(image.read_bytes()).hexdigest(),
        "image_size": SIZE,
        "reviewed_by": "regression-agent",
        "visual_notes": f"Observed a framed {kind} chart with blue signal and orange dashed reference; checked both axis endpoints.",
        "plot_box": BOX,
        "axes": {"x": {"ticks": x_ticks}, "y": {"ticks": y_ticks}},
        "series": [],
    }
    truth: dict[str, list[tuple[float, float]]] = {}
    if kind == "bar":
        if y_scale == "normalized":
            signal_values, reference_values = ((160, 0.2), (280, 0.5), (400, 0.3), (520, 0.7)), ((220, 0.4), (340, 0.6), (460, 0.2))
        else:
            signal_values, reference_values = ((160, 2), (280, 5), (400, 3), (520, 7)), ((220, 4), (340, 6), (460, 2))
        for series_name, color_values in (("signal", signal_values), ("reference", reference_values)):
            if direct:
                bars = [{"x": center / 52 - 80 / 52, "y": value, "width": 48 / 52} for center, value in color_values]
                # Use exact x positions rather than the approximate expression above.
                bars = [{"x": (center - BOX[0]) / 52, "y": value, "width": 48 / 52} for center, value in color_values]
                review["series"].append({"name": series_name, "pixel_bars": [], "bars": bars})
            else:
                review["series"].append({"name": series_name, "pixel_bars": [
                    {"x_px": center, "value_px": ypixel(value), "width_px": 48} for center, value in color_values
                ], "bars": []})
            truth[series_name] = [((center - BOX[0]) / 52, value) for center, value in color_values]
    else:
        starts = (("signal", 0.1, 0.07), ("reference", 0.2, 0.05)) if y_scale == "normalized" else (("signal", 1.0, 0.7), ("reference", 2.0, 0.5))
        for series_name, start, step in starts:
            values = [(index, start + index * step) for index in range(11)]
            if direct:
                review["series"].append({"name": series_name, "pixel_points": [], "points": values})
            else:
                review["series"].append({"name": series_name, "pixel_points": [
                    [BOX[0] + index * 52, ypixel(value)] for index, value in values
                ], "points": []})
            truth[series_name] = values
    review_path = directory / "agent_review.json"
    review_path.write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")
    return {"dir": directory, "image": image, "meta": meta_path, "review": review_path, "truth": truth, "meta_doc": meta}


def run_case(case: dict, output: Path, env_extra: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("DIGITIZE_AGENT_REVIEW", None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run([sys.executable, str(ENTRY), str(case["image"]), str(case["meta"]), str(output)],
                          cwd="/", text=True, capture_output=True, env=env)


def read_rows(output: Path) -> dict[str, list[tuple[float, float]]]:
    rows: dict[str, list[tuple[float, float]]] = {}
    with (output / "data.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            rows.setdefault(row["series"], []).append((float(row["x"]), float(row["y"])))
    return rows


def assert_close(case: dict, output: Path, tolerance: float = 1e-8) -> float:
    actual = read_rows(output)
    worst = 0.0
    for series, expected in case["truth"].items():
        if len(actual.get(series, [])) != len(expected):
            raise AssertionError(f"{series}: row count {len(actual.get(series, []))} != {len(expected)}")
        for (ax, ay), (ex, ey) in zip(actual[series], expected):
            worst = max(worst, abs(ax - ex), abs(ay - ey))
    if worst > tolerance:
        raise AssertionError(f"worst error {worst} > {tolerance}")
    return worst


def file_hashes(output: Path) -> dict[str, str]:
    return {path.name: __import__("hashlib").sha256(path.read_bytes()).hexdigest()
            for path in sorted(output.iterdir()) if path.is_file()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path.cwd() / "self-check-work")
    args = parser.parse_args()
    work = args.work.resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    checks: list[dict] = []

    def record(name: str, function) -> None:
        try:
            detail = function()
            checks.append({"name": name, "ok": True, "detail": detail})
        except Exception as exc:
            checks.append({"name": name, "ok": False, "detail": f"{type(exc).__name__}: {exc}"})

    def success_case(name: str, kind: str = "line", y_scale: str = "linear", direct: bool = False,
                     strict: bool = False) -> dict:
        case = make_case(work / name, name, kind, y_scale, direct, strict)
        output = work / name / "output"
        completed = run_case(case, output)
        if completed.returncode != 0:
            raise AssertionError(f"exit={completed.returncode}, stderr={completed.stderr.strip()}")
        audit = subprocess.run([sys.executable, str(SKILL / "scripts" / "audit_output.py"), str(output)],
                               text=True, capture_output=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        if audit.returncode != 0:
            raise AssertionError(audit.stdout + audit.stderr)
        worst = assert_close(case, output)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        if strict and set(result) != {"case_id", "status", "data_csv", "figure_svg"}:
            raise AssertionError(f"strict contract leaked fields: {sorted(result)}")
        return {"rows": sum(len(value) for value in read_rows(output).values()), "worst_error": worst,
                "status": result.get("status")}

    record("linear_pixel_points", lambda: success_case("linear"))
    record("log_pixel_points", lambda: success_case("log", y_scale="log"))
    record("normalized_linear_axis", lambda: success_case("normalized", y_scale="normalized"))
    record("pixel_bars", lambda: success_case("bars", kind="bar"))
    record("direct_agent_estimates", lambda: success_case("direct", direct=True))
    record("strict_sibling_contract", lambda: success_case("strict", strict=True))

    def missing_review() -> dict:
        case = make_case(work / "missing-review", "missing-review")
        case["review"].unlink()
        output = work / "missing-review" / "output"
        completed = run_case(case, output)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        assert completed.returncode == 3 and result["status"] == "failed"
        assert not (output / "data.csv").exists() and not (output / "figure.svg").exists()
        return {"exit_code": completed.returncode, "status": result["status"]}

    record("missing_review_fails_honestly", missing_review)

    def stale_review() -> dict:
        case = make_case(work / "stale-review", "stale-review")
        review = json.loads(case["review"].read_text(encoding="utf-8"))
        review["image_sha256"] = "0" * 64
        case["review"].write_text(json.dumps(review), encoding="utf-8")
        output = work / "stale-review" / "output"
        completed = run_case(case, output)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        assert completed.returncode == 3 and result["status"] == "failed"
        return {"exit_code": completed.returncode, "status": result["status"]}

    record("stale_review_fails_honestly", stale_review)

    def todo_review() -> dict:
        case = make_case(work / "todo-review", "todo-review")
        generated = work / "todo-review" / "generated-review.json"
        template = subprocess.run([sys.executable, str(SKILL / "scripts" / "review_template.py"),
                                   str(case["image"]), str(case["meta"]), str(generated)],
                                  text=True, capture_output=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        assert template.returncode == 0, template.stderr
        skeleton = json.loads(generated.read_text(encoding="utf-8"))
        assert skeleton["image_size"] == SIZE and len(skeleton["series"]) == 2
        shutil.copyfile(generated, case["review"])
        output = work / "todo-review" / "output"
        completed = run_case(case, output)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        assert completed.returncode == 3 and result["status"] == "failed"
        return {"exit_code": completed.returncode, "status": result["status"], "template_generated": True}

    record("template_placeholders_fail_honestly", todo_review)

    def unknown_series() -> dict:
        case = make_case(work / "unknown-series", "unknown-series")
        review = json.loads(case["review"].read_text(encoding="utf-8"))
        review["series"].append({"name": "invented", "points": [[0, 1], [1, 2]]})
        case["review"].write_text(json.dumps(review), encoding="utf-8")
        output = work / "unknown-series" / "output"
        completed = run_case(case, output)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        assert completed.returncode == 3 and result["status"] == "failed"
        return {"exit_code": completed.returncode, "status": result["status"]}

    record("unknown_series_fails_honestly", unknown_series)

    def determinism() -> dict:
        case = make_case(work / "determinism", "determinism")
        first_output = work / "determinism" / "output-a"
        second_output = work / "determinism" / "output-b"
        assert run_case(case, first_output).returncode == 0
        assert run_case(case, second_output).returncode == 0
        first_hashes, second_hashes = file_hashes(first_output), file_hashes(second_output)
        assert first_hashes == second_hashes
        return {"byte_identical_files": len(first_hashes)}

    record("determinism", determinism)

    def standard_library_only() -> dict:
        blocked = {"numpy", "PIL", "cv2", "matplotlib", "scipy"}
        imports = set()
        for path in (SKILL / "scripts").glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imports.add(node.module.split(".")[0])
        assert not (imports & blocked), sorted(imports & blocked)
        return {"blocked_imports": [], "python_files": len(list((SKILL / "scripts").glob("*.py")))}

    record("standard_library_only", standard_library_only)

    report = {"ok": all(check["ok"] for check in checks), "passed": sum(check["ok"] for check in checks),
              "total": len(checks), "checks": checks}
    report_path = work / "regression-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
