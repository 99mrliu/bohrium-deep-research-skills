#!/usr/bin/env python3
"""Failure-first r3 reproduction; every input record is synthetic."""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

from matplotlib.figure import Figure

BUNDLE = Path(__file__).resolve().parents[1]


def write_case(case: Path) -> tuple[Path, Path]:
    case.mkdir(parents=True, exist_ok=True)
    groups = [
        "Vehicle control group",
        "LPS challenge group",
        "LPS plus dexamethasone",
        "Dexamethasone alone",
    ]
    design = {
        "columns": {"group": "condition", "unit": "mouse", "technical": "well", "value": "response"},
        "groups": groups,
        "paired": False,
        "error_bar": "SEM",
        "scale": "linear",
        "y_label": "Response (AU)",
        "unit_name": "mice",
        "width_cm": 5.5,
        "case_id": "synthetic-r3-layout-contract",
        "output_contract": [
            {"name": "case_id", "type": "string", "required": True},
            {"name": "figure_svg", "type": "string", "required": True},
            {"name": "unmapped_scientific_claim", "type": "string", "required": True},
        ],
    }
    raw = case / "raw.csv"
    with raw.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["condition", "mouse", "well", "response"])
        for group_index, group in enumerate(groups):
            for unit_index in range(1, 4):
                for well in (1, 2):
                    value = 10 * group_index + 2 * unit_index + well
                    writer.writerow([group, f"M{unit_index:02d}", well, value])
    design_path = case / "design.json"
    design_path.write_text(json.dumps(design, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return raw, design_path


def execute(raw: Path, design: Path, out: Path) -> list[str]:
    spec = importlib.util.spec_from_file_location("cellcount_r3_reproduction", BUNDLE / "cellcount_core.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load cellcount_core.py")
    core = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = core
    spec.loader.exec_module(core)

    violations: list[str] = []
    original_savefig = Figure.savefig

    def checked_savefig(figure: Figure, *args: object, **kwargs: object) -> object:
        target = Path(str(args[0])) if args else None
        if target is not None and target.suffix == ".svg":
            figure.canvas.draw()
            renderer = figure.canvas.get_renderer()
            frame = figure.bbox
            artists = []
            for axis in figure.axes:
                artists.extend([axis.yaxis.label, *axis.get_xticklabels(), *axis.get_yticklabels()])
            for artist in artists:
                if not artist.get_visible() or not artist.get_text():
                    continue
                if artist in axis.get_yticklabels():
                    tick_value = artist.get_position()[1]
                    ylo, yhi = sorted(axis.get_ylim())
                    if not ylo <= tick_value <= yhi:
                        continue
                box = artist.get_window_extent(renderer=renderer)
                if box.x0 < frame.x0 - 0.5 or box.y0 < frame.y0 - 0.5 or box.x1 > frame.x1 + 0.5 or box.y1 > frame.y1 + 0.5:
                    violations.append(
                        f"text outside canvas: {artist.get_text()!r}; "
                        f"bbox=({box.x0:.2f},{box.y0:.2f},{box.x1:.2f},{box.y1:.2f}), "
                        f"canvas=({frame.x0:.2f},{frame.y0:.2f},{frame.x1:.2f},{frame.y1:.2f})"
                    )
        return original_savefig(figure, *args, **kwargs)

    Figure.savefig = checked_savefig
    try:
        core.run(raw, design, out)
    finally:
        Figure.savefig = original_savefig

    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    if "unmapped_scientific_claim" not in result:
        violations.append("object-array output_contract field was omitted: unmapped_scientific_claim")
    if result.get("status") != "partial":
        violations.append(f"unmapped required contract field did not produce partial status: {result.get('status')!r}")
    return violations


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expect-fail", action="store_true")
    parser.add_argument("--output", type=Path, help="optional persistent output directory for visual inspection")
    args = parser.parse_args()
    if args.output:
        case = args.output.parent / "case"
        raw, design = write_case(case)
        violations = execute(raw, design, args.output)
    else:
        with tempfile.TemporaryDirectory(prefix="cellcount-r3-repro-") as tmp:
            root = Path(tmp)
            raw, design = write_case(root / "case")
            violations = execute(raw, design, root / "out")
    if args.expect_fail:
        if not violations:
            print("ERROR: baseline unexpectedly satisfies the strengthened contract")
            return 1
        print("EXPECTED FAILURES REPRODUCED")
        for item in violations:
            print("-", item)
        return 0
    if violations:
        print("CONTRACT FAILURES")
        for item in violations:
            print("-", item)
        return 1
    print("PASS: all text is inside the canvas; object-array contract fields are retained with honest partial")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
