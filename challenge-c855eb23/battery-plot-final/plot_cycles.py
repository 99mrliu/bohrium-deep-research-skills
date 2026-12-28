#!/usr/bin/env python3
"""Plot battery charge/discharge curves and cycling performance.

Usage: python -X utf8 plot_cycles.py <data.csv> <request.json> <output_dir>
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

from battery_core import InputError, load_request, metrics_document, parse_battery_csv, validate_request


def _colour_palette() -> list[str]:
    return list(plt.get_cmap("tab10").colors)


def _padded_limits(values: list[float], include_zero: bool = False) -> tuple[float, float]:
    finite = [float(value) for value in values if math.isfinite(float(value))]
    if not finite:
        return (0.0, 1.0)
    low, high = min(finite), max(finite)
    if include_zero:
        low = min(low, 0.0)
    if high <= low:
        pad = max(abs(high) * 0.05, 0.5)
    else:
        pad = (high - low) * 0.06
    return low - pad, high + pad


def render_figure(parsed, request: dict, output_dir: Path) -> dict:
    clean = validate_request(request)
    width_cm = clean["width_cm"]
    plt.rcParams.update({
        "font.family": "Arial",
        "font.size": 6,
        "axes.labelsize": 6,
        "axes.titlesize": 7,
        "xtick.labelsize": 6,
        "ytick.labelsize": 6,
        "legend.fontsize": 6,
        "svg.fonttype": "none",
        "svg.hashsalt": "battery-plot-final",
        "pdf.fonttype": 42,
        "axes.linewidth": 0.6,
        "lines.linewidth": 0.8,
        "path.simplify": False,
        "savefig.facecolor": "white",
    })
    fig, (ax_curve, ax_cycle) = plt.subplots(
        2, 1, figsize=(width_cm / 2.54, 10.8 / 2.54), sharex=False
    )
    fig.subplots_adjust(left=0.15, right=0.85, top=0.88, bottom=0.11, hspace=0.62)

    requested = clean["cycles"]
    plotted_cycles = [cycle for cycle in requested if cycle in parsed.curves]
    palette = _colour_palette()
    colours = {cycle: palette[index % len(palette)] for index, cycle in enumerate(plotted_cycles)}
    all_voltage: list[float] = []
    all_capacity: list[float] = []
    for cycle in plotted_cycles:
        colour = colours[cycle]
        halves = parsed.curves[cycle]
        for phase, gid_prefix, linestyle in (
            ("charge", "chg", "-"),
            ("discharge", "dchg", (0, (3.0, 1.8))),
        ):
            half = halves.get(phase)
            if half is None:
                continue
            line, = ax_curve.plot(
                np.asarray(half.capacity_mah) * 1000.0 / clean["active_mass_mg"],
                np.asarray(half.voltage_v),
                color=colour,
                linestyle=linestyle,
                linewidth=0.8,
                solid_capstyle="round",
                dash_capstyle="round",
            )
            line.set_gid(f"{gid_prefix}-{cycle}")
            all_voltage.extend(half.voltage_v)
            all_capacity.extend(
                value * 1000.0 / clean["active_mass_mg"] for value in half.capacity_mah
            )

    ax_curve.set_xlabel("Specific capacity (mAh g$^{-1}$)")
    ax_curve.set_ylabel("Voltage (V)")
    ax_curve.set_xlim(_padded_limits(all_capacity, include_zero=True))
    ax_curve.set_ylim(_padded_limits(all_voltage))
    ax_curve.xaxis.set_major_formatter(plt.FuncFormatter(lambda value, _: f"{value:g}"))
    ax_curve.yaxis.set_major_formatter(plt.FuncFormatter(lambda value, _: f"{value:g}"))
    for spine in ("top", "right"):
        ax_curve.spines[spine].set_visible(False)

    if plotted_cycles:
        handles = [
            Line2D([0], [0], color=colours[cycle], lw=0.8, linestyle="-")
            for cycle in plotted_cycles
        ]
        labels = [f"Cycle {cycle}" for cycle in plotted_cycles]
        legend = ax_curve.legend(
            handles,
            labels,
            loc="lower center",
            bbox_to_anchor=(0.5, 1.01),
            ncol=min(len(labels), 6 if width_cm > 10 else 3),
            frameon=False,
            handlelength=1.6,
            handletextpad=0.4,
            columnspacing=0.8,
            borderaxespad=0.0,
        )
        for text, cycle in zip(legend.get_texts(), plotted_cycles):
            text.set_gid(f"cyclabel-{cycle}")

    cycle_numbers = [metric.cycle for metric in parsed.metrics]
    retention_points = [
        (metric.cycle, metric.retention_pct)
        for metric in parsed.metrics if metric.retention_pct is not None
    ]
    ce_points = [
        (metric.cycle, metric.coulombic_efficiency_pct)
        for metric in parsed.metrics if metric.coulombic_efficiency_pct is not None
    ]
    retention_line = None
    ce_line = None
    if retention_points:
        xs, ys = zip(*retention_points)
        retention_line, = ax_cycle.plot(
            xs, ys, color="#0072B2", marker="o", markersize=2.6,
            linewidth=0.7, linestyle="-"
        )
        retention_line.set_gid("retention")
        ax_cycle.set_ylabel("Capacity retention (%)", color="#0072B2")
        ax_cycle.tick_params(axis="y", colors="#0072B2")
        ax_cycle.set_ylim(_padded_limits(list(ys)))
    else:
        ax_cycle.set_ylabel("Capacity retention (%)")
        ax_cycle.set_ylim(0, 110)
    if ce_points:
        ce_axis = ax_cycle.twinx()
        xs, ys = zip(*ce_points)
        ce_line, = ce_axis.plot(
            xs, ys, color="#D55E00", marker="s", markersize=2.4,
            linewidth=0.7, linestyle="--"
        )
        ce_line.set_gid("ce")
        ce_axis.set_ylabel("Coulombic efficiency (%)", color="#D55E00")
        ce_axis.tick_params(axis="y", colors="#D55E00")
        ce_axis.set_ylim(_padded_limits(list(ys)))
        ce_axis.spines["right"].set_visible(True)
        ce_axis.spines["right"].set_linewidth(0.6)
        ce_axis.spines["top"].set_visible(False)
    ax_cycle.set_xlabel("Cycle number")
    if cycle_numbers:
        ax_cycle.set_xlim(min(cycle_numbers) - 0.5, max(cycle_numbers) + 0.5)
    ax_cycle.xaxis.set_major_locator(plt.MaxNLocator(integer=True, nbins=7))
    for spine in ("top", "right"):
        if spine == "right" and ce_line is not None:
            continue
        ax_cycle.spines[spine].set_visible(False)

    if retention_line is not None or ce_line is not None:
        handles = []
        labels = []
        if retention_line is not None:
            handles.append(retention_line)
            labels.append("Capacity retention")
        if ce_line is not None:
            handles.append(ce_line)
            labels.append("Coulombic efficiency")
        ax_cycle.legend(
            handles, labels, loc="lower center", bbox_to_anchor=(0.5, 1.01),
            ncol=2, frameon=False, handlelength=1.8, columnspacing=1.0,
            borderaxespad=0.0,
        )

    svg_path = output_dir / "figure.svg"
    png_path = output_dir / "figure.png"
    fig.savefig(svg_path, format="svg", metadata={"Date": None, "Creator": "battery-plot-final"})
    fig.savefig(png_path, format="png", dpi=300, metadata={"Software": "battery-plot-final"})
    plt.close(fig)
    return {
        "plotted_cycles": plotted_cycles,
        "retention_points": len(retention_points),
        "ce_points": len(ce_points),
        "svg": svg_path.name,
        "png": png_path.name,
    }


def validate_svg(path: Path, request: dict, parsed, render_info: dict) -> None:
    tree = ET.parse(path)
    root = tree.getroot()
    ids = [node.attrib["id"] for node in root.iter() if "id" in node.attrib]
    if len(ids) != len(set(ids)):
        raise InputError("generated SVG contains duplicate element IDs")
    id_set = set(ids)
    for cycle in render_info["plotted_cycles"]:
        for prefix in ("chg", "dchg"):
            gid = f"{prefix}-{cycle}"
            if prefix == "chg" and "charge" not in parsed.curves[cycle]:
                continue
            if prefix == "dchg" and "discharge" not in parsed.curves[cycle]:
                continue
            if gid not in id_set:
                raise InputError(f"generated SVG is missing required gid {gid}")
        if f"cyclabel-{cycle}" not in id_set:
            raise InputError(f"generated SVG is missing required gid cyclabel-{cycle}")
    if render_info["retention_points"] and "retention" not in id_set:
        raise InputError("generated SVG is missing retention points")
    if render_info["ce_points"] and "ce" not in id_set:
        raise InputError("generated SVG is missing coulombic-efficiency points")
    text_content = " ".join(
        "".join(node.itertext()) for node in root.iter() if node.tag.endswith("text")
    )
    compact_text = re.sub(r"\s+", "", text_content)
    for required_text in ("Specificcapacity", "mAhg", "Voltage(V)", "Cyclenumber"):
        if required_text not in compact_text:
            raise InputError(f"generated SVG is missing editable text: {required_text}")
    if any(node.tag.endswith("image") for node in root.iter()):
        raise InputError("generated SVG must not embed a raster image")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 3:
        print("Usage: python -X utf8 plot_cycles.py <data.csv> <request.json> <output_dir>", file=sys.stderr)
        return 2
    data_path, request_path, output_arg = args
    output_dir = Path(output_arg)
    try:
        request = load_request(request_path)
        parsed = parse_battery_csv(data_path, request)
        output_dir.mkdir(parents=True, exist_ok=True)
        render_info = render_figure(parsed, request, output_dir)
        validate_svg(output_dir / "figure.svg", request, parsed, render_info)
        metrics = metrics_document(parsed, request, data_path)
        (output_dir / "metrics.json").write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        result = {
            "case_id": request.get("case_id", Path(data_path).stem),
            "status": "complete",
            "figure_svg": "figure.svg",
            "figure_png": "figure.png",
            "metrics_json": "metrics.json",
            "plotted_cycles": render_info["plotted_cycles"],
            "retention_point_count": render_info["retention_points"],
            "coulombic_efficiency_point_count": render_info["ce_points"],
        }
        (output_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(
            f"Wrote {output_dir / 'figure.svg'}; cycles={render_info['plotted_cycles']}; "
            f"retention_points={render_info['retention_points']}; ce_points={render_info['ce_points']}"
        )
        return 0
    except (InputError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
