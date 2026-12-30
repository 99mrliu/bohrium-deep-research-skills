#!/usr/bin/env python3
"""Plot battery charge/discharge curves and cycling performance.

Usage: python -X utf8 plot_cycles.py <data.csv> <request.json> <output_dir>
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.legend_handler import HandlerTuple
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

    # Mathtext keeps the superscript editable while allowing Matplotlib's
    # math-font fallback when Arial lacks U+207B.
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
            (
                Line2D([0], [0], color=colours[cycle], lw=0.8, linestyle="-"),
                Line2D([0], [0], color=colours[cycle], lw=0.8, linestyle=(0, (3.0, 1.8))),
            )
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
            handler_map={tuple: HandlerTuple(ndivide=None)},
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
    expected_curve_ids: set[str] = set()
    for cycle in render_info["plotted_cycles"]:
        if "charge" in parsed.curves[cycle]:
            expected_curve_ids.add(f"chg-{cycle}")
        if "discharge" in parsed.curves[cycle]:
            expected_curve_ids.add(f"dchg-{cycle}")
    actual_curve_ids = {value for value in id_set if value.startswith(("chg-", "dchg-"))}
    if actual_curve_ids != expected_curve_ids:
        raise InputError(
            f"generated SVG curve gids do not match available halves: "
            f"expected={sorted(expected_curve_ids)}, actual={sorted(actual_curve_ids)}"
        )
    actual_labels = {
        int(value.split("-", 1)[1])
        for value in id_set
        if value.startswith("cyclabel-") and value.split("-", 1)[1].isdigit()
    }
    if actual_labels != set(render_info["plotted_cycles"]):
        raise InputError("generated SVG contains missing or stale cycle labels")
    width_match = re.fullmatch(r"([0-9.]+)pt", root.attrib.get("width", ""))
    if not width_match:
        raise InputError("generated SVG width is not expressed in points")
    expected_width_pt = float(request["width_cm"]) / 2.54 * 72.0
    if abs(float(width_match.group(1)) - expected_width_pt) > 1e-3:
        raise InputError("generated SVG width does not match width_cm")
    text_content = " ".join(
        "".join(node.itertext()) for node in root.iter() if node.tag.endswith("text")
    )
    compact_text = re.sub(r"\s+", "", text_content)
    for required_text in ("Specificcapacity", "mAhg", "Voltage(V)", "Cyclenumber"):
        if required_text not in compact_text:
            raise InputError(f"generated SVG is missing editable text: {required_text}")
    if any(node.tag.endswith("image") for node in root.iter()):
        raise InputError("generated SVG must not embed a raster image")
    for node in root.iter():
        if not node.tag.endswith("text"):
            continue
        style = node.attrib.get("style", "")
        match = re.search(r"font-size:\s*([0-9.]+)px", style)
        if match and not 5.0 <= float(match.group(1)) <= 7.0:
            raise InputError("generated SVG contains text outside the 5–7 pt contract")


def _load_request_context(request_path: Path, request: dict[str, Any]) -> dict[str, Any]:
    """Preserve platform case metadata supplied next to the request JSON."""
    context = dict(request)
    for candidate in (request_path.parent / "case.json", request_path.parent / "output_contract.json"):
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        if not context.get("case_id") and payload.get("case_id"):
            context["case_id"] = payload["case_id"]
        if not context.get("output_contract"):
            if payload.get("output_contract") is not None:
                context["output_contract"] = payload["output_contract"]
            elif candidate.name == "output_contract.json":
                context["output_contract"] = payload
    return context


def _looks_like_path(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    suffix = Path(value.strip()).suffix.lower()
    return suffix in {".svg", ".png", ".json", ".csv", ".txt", ".md"}


def _contract_fields(contract: Any) -> list[dict[str, Any]]:
    """Normalize unified fields, direct-map, and JSON-Schema output contracts."""
    if not contract:
        return []
    fields: dict[str, dict[str, Any]] = {}

    def add(name: Any, schema: Any = None, declared: Any = None, required: bool = True) -> None:
        if name is None:
            return
        key = str(name)
        schema_dict = schema if isinstance(schema, dict) else ({"type": schema} if isinstance(schema, str) else {})
        declared_path = declared.strip() if _looks_like_path(declared) else ""
        if not declared_path:
            for candidate in ("path", "filename", "file", "output", "const", "default"):
                if _looks_like_path(schema_dict.get(candidate)):
                    declared_path = str(schema_dict[candidate]).strip()
                    break
        if key in fields:
            previous = fields[key]
            fields[key] = {
                "name": key,
                "schema": previous["schema"] or schema_dict,
                "declared": previous["declared"] or declared_path,
                "required": previous["required"] or bool(required),
            }
            return
        fields[key] = {
            "name": key,
            "schema": schema_dict,
            "declared": declared_path,
            "required": bool(required),
        }

    def add_entries(value: Any, required_names: set[str]) -> None:
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, str):
                    name = Path(entry).stem if _looks_like_path(entry) else entry
                    add(name, declared=entry, required=name in required_names or not required_names)
                elif isinstance(entry, dict):
                    name = entry.get("name", entry.get("field_id", entry.get("id", entry.get("key"))))
                    declared = next(
                        (entry[key] for key in ("path", "filename", "file", "output") if key in entry), None,
                    )
                    add(
                        name, entry.get("schema", entry), declared,
                        bool(entry.get("required", name in required_names or not required_names)),
                    )
        elif isinstance(value, dict):
            for name, entry in value.items():
                add(
                    name, entry if isinstance(entry, dict) else None,
                    entry if _looks_like_path(entry) else None,
                    name in required_names or not required_names,
                )

    if isinstance(contract, list):
        add_entries(contract, set())
        return list(fields.values())
    if not isinstance(contract, dict):
        return []

    required_names = {
        str(name) for key in ("required", "required_fields")
        if isinstance(contract.get(key), list) for name in contract[key]
    }
    properties = contract.get("properties")
    if isinstance(properties, dict):
        add_entries(properties, required_names)
    for special in ("fields", "required_outputs", "outputs", "files", "artifacts"):
        if special in contract:
            add_entries(contract[special], required_names)
    for name in sorted(required_names):
        if name not in fields:
            add(name, required=True)
    if fields:
        return list(fields.values())

    for name, schema in contract.items():
        if name in {
            "type", "required", "required_fields", "additionalProperties",
            "$schema", "title", "description",
        }:
            continue
        add(name, schema, schema if _looks_like_path(schema) else None,
            name in required_names or not required_names)
    return list(fields.values())


def _strict_contract_names(contract: Any) -> set[str] | None:
    if isinstance(contract, dict) and contract.get("additionalProperties") is False:
        names = {field["name"] for field in _contract_fields(contract)}
        names.add("case_id")
        return names
    return None


def _status_value(schema: dict[str, Any], complete: bool) -> str:
    enum = schema.get("enum", [])
    if isinstance(enum, list) and enum:
        preferred = ("complete", "success", "completed", "ok") if complete else ("partial", "failed", "error", "incomplete")
        return next((str(value) for value in preferred if value in enum), str(enum[0]))
    return "complete" if complete else "partial"


def _safe_declared_path(output_dir: Path, declared: str) -> Path:
    relative = Path(declared)
    if relative.is_absolute() or ".." in relative.parts or not relative.name:
        raise InputError(f"unsafe output_contract path: {declared!r}")
    destination = output_dir / relative
    root = output_dir.resolve()
    resolved = destination.resolve()
    if root != resolved and root not in resolved.parents:
        raise InputError(f"output_contract path escapes output directory: {declared!r}")
    return destination


def _export_declared_file(output_dir: Path, source: Path, field: dict[str, Any]) -> str:
    default = source.name
    declared = field.get("declared", "")
    if not declared or declared == default:
        return default
    destination = _safe_declared_path(output_dir, declared)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.resolve() != source.resolve():
        shutil.copyfile(source, destination)
    return declared


def _write_cycles_csv(parsed, request: dict[str, Any], path: Path) -> None:
    import csv

    clean = validate_request(request)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "cycle", "charge_mAh", "discharge_mAh", "charge_mAh_g", "discharge_mAh_g",
            "retention_pct", "coulombic_efficiency_pct",
        ])
        for metric in parsed.metrics:
            halves = parsed.curves[metric.cycle]
            charge = halves["charge"].total_mah if "charge" in halves else None
            discharge = halves["discharge"].total_mah if "discharge" in halves else None
            writer.writerow([
                metric.cycle, charge, discharge, metric.charge_mah_g,
                metric.discharge_mah_g, metric.retention_pct, metric.coulombic_efficiency_pct,
            ])


def _write_summary(parsed, request: dict[str, Any], metrics: dict[str, Any], render_info: dict[str, Any], path: Path) -> None:
    clean = validate_request(request)
    lines = [
        f"case_id: {request.get('case_id', metrics['source_csv'])}",
        f"source_csv: {metrics['source_csv']}",
        f"source_csv_sha256: {metrics['source_csv_sha256']}",
        f"source_rows: {parsed.row_count}",
        f"active_mass_mg: {clean['active_mass_mg']}",
        f"plotted_cycles: {render_info['plotted_cycles']}",
        f"retention_point_count: {render_info['retention_points']}",
        f"coulombic_efficiency_point_count: {render_info['ce_points']}",
        "formulas:",
        f"  specific_capacity_mAh_g = {metrics['formulas']['specific_capacity_mAh_g']}",
        f"  retention_pct = {metrics['formulas']['retention_pct']}",
        f"  coulombic_efficiency_pct = {metrics['formulas']['coulombic_efficiency_pct']}",
        "No missing measurement was synthesized; absent cycles/halves remain absent.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _contract_value(
    name: str,
    field: dict[str, Any],
    request: dict[str, Any],
    data_path: Path,
    output_dir: Path,
    parsed,
    metrics: dict[str, Any],
    render_info: dict[str, Any],
    complete: bool,
    errors: list[str],
) -> tuple[bool, Any]:
    key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if key in {"case_id", "case_identifier"}:
        return True, request.get("case_id", data_path.stem)
    if key in {"status", "run_status"} or key.endswith("_status"):
        return True, _status_value(field["schema"], complete)
    if key in {"complete", "success"}:
        return True, complete
    if key in {"errors", "warnings", "uncertainty", "uncertainties", "limitations"}:
        return True, list(errors)
    if key in {"figure_svg", "svg", "figure"}:
        return True, _export_declared_file(output_dir, output_dir / "figure.svg", field)
    if key in {"figure_png", "png", "preview", "figure_preview"}:
        return True, _export_declared_file(output_dir, output_dir / "figure.png", field)
    if key in {"metrics_json", "metrics"}:
        return True, _export_declared_file(output_dir, output_dir / "metrics.json", field)
    if key in {"cycles_csv", "capacity_csv", "cycle_metrics_csv"}:
        return True, _export_declared_file(output_dir, output_dir / "cycles.csv", field)
    if key in {"summary", "summary_txt", "run_summary"}:
        return True, _export_declared_file(output_dir, output_dir / "summary.txt", field)
    if key in {"result", "result_json"}:
        return True, field.get("declared") or "result.json"
    if key in {"source_csv", "input_csv", "data_csv"}:
        return True, data_path.name
    if key in {"plotted_cycles", "available_requested_cycles"}:
        return True, list(render_info["plotted_cycles"])
    if key == "skipped_requested_cycles":
        return True, list(metrics["skipped_requested_cycles"])
    if key in {"retention_point_count", "retention_points"}:
        return True, render_info["retention_points"]
    if key in {"coulombic_efficiency_point_count", "ce_point_count", "ce_points"}:
        return True, render_info["ce_points"]
    if key in {"cycle_metrics", "capacity_metrics", "derivations"}:
        return True, metrics["derivations"]
    if key in {"source_csv_sha256", "input_sha256"}:
        return True, metrics["source_csv_sha256"]
    if field["required"]:
        errors.append(f"required output_contract field {name!r} has no honest automatic mapping")
    return field["required"], None


def _build_result(
    request: dict[str, Any],
    data_path: Path,
    output_dir: Path,
    parsed,
    metrics: dict[str, Any],
    render_info: dict[str, Any],
) -> dict[str, Any]:
    errors: list[str] = []
    result: dict[str, Any] = {
        "case_id": request.get("case_id", data_path.stem),
        "status": "complete",
        "complete": True,
        "errors": errors,
        "figure_svg": "figure.svg",
        "figure_png": "figure.png",
        "metrics_json": "metrics.json",
        "cycles_csv": "cycles.csv",
        "summary_txt": "summary.txt",
        "plotted_cycles": list(render_info["plotted_cycles"]),
        "retention_point_count": render_info["retention_points"],
        "coulombic_efficiency_point_count": render_info["ce_points"],
    }
    contract = request.get("output_contract")
    for field in _contract_fields(contract):
        known, value = _contract_value(
            field["name"], field, request, data_path, output_dir, parsed, metrics, render_info, True, errors,
        )
        # Preserve every declared key. Unknown optional values remain null
        # without making an otherwise complete run partial.
        result[field["name"]] = value
    complete = not errors
    result["complete"] = complete
    result["status"] = "complete" if complete else "partial"
    result["errors"] = errors
    # Re-apply status/complete through each declared schema after the final
    # effective status is known.
    for field in _contract_fields(contract):
        key = re.sub(r"[^a-z0-9]+", "_", field["name"].lower()).strip("_")
        if key in {"status", "run_status"} or key.endswith("_status"):
            result[field["name"]] = _status_value(field["schema"], complete)
        elif key in {"complete", "success"}:
            result[field["name"]] = complete
    allowed = _strict_contract_names(contract)
    if allowed is not None:
        result = {key: value for key, value in result.items() if key in allowed}
        result["case_id"] = request.get("case_id", data_path.stem)
    return result


def _write_failure_result(output_dir: Path, request: dict[str, Any], data_path: Path, error: str) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "case_id": request.get("case_id", data_path.stem),
        "status": "failed",
        "complete": False,
        "errors": [error],
    }
    contract = request.get("output_contract")
    for field in _contract_fields(contract):
        key = re.sub(r"[^a-z0-9]+", "_", field["name"].lower()).strip("_")
        if key in {"status", "run_status"} or key.endswith("_status"):
            result[field["name"]] = _status_value(field["schema"], False)
        elif key in {"complete", "success"}:
            result[field["name"]] = False
        elif key in {"errors", "warnings", "uncertainty", "uncertainties", "limitations"}:
            result[field["name"]] = [error]
        elif key in {"case_id", "case_identifier"}:
            result[field["name"]] = request.get("case_id", data_path.stem)
        else:
            result[field["name"]] = None
    allowed = _strict_contract_names(contract)
    if allowed is not None:
        result = {key: value for key, value in result.items() if key in allowed}
        result["case_id"] = request.get("case_id", data_path.stem)
    (output_dir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 3:
        print("Usage: python -X utf8 plot_cycles.py <data.csv> <request.json> <output_dir>", file=sys.stderr)
        return 2
    data_path, request_path, output_arg = args
    output_dir = Path(output_arg)
    try:
        request = load_request(request_path)
        request = _load_request_context(Path(request_path), request)
        parsed = parse_battery_csv(data_path, request)
        output_dir.mkdir(parents=True, exist_ok=True)
        render_info = render_figure(parsed, request, output_dir)
        validate_svg(output_dir / "figure.svg", request, parsed, render_info)
        metrics = metrics_document(parsed, request, data_path)
        (output_dir / "metrics.json").write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        _write_cycles_csv(parsed, request, output_dir / "cycles.csv")
        _write_summary(parsed, request, metrics, render_info, output_dir / "summary.txt")
        result = _build_result(request, Path(data_path), output_dir, parsed, metrics, render_info)
        (output_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        if not result.get("complete", True):
            print("ERROR: result.json is partial; see errors field", file=sys.stderr)
            return 2
        print(
            f"Wrote {output_dir / 'figure.svg'}; cycles={render_info['plotted_cycles']}; "
            f"retention_points={render_info['retention_points']}; ce_points={render_info['ce_points']}"
        )
        return 0
    except (InputError, OSError, json.JSONDecodeError, UnicodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        try:
            _write_failure_result(output_dir, locals().get("request", {}), Path(data_path), str(exc))
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
