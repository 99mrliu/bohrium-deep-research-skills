#!/usr/bin/env python3
"""Statistical truth core for independent biological samples and technical repeats."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import t as student_t


MISSING = {"", "na", "nan", "n/a", "none", "null"}
ERROR_LABELS = {"SD": "SD", "SEM": "SEM", "CI95": "95% CI"}


@dataclass(frozen=True)
class Design:
    group_col: str
    unit_col: str
    technical_col: str | None
    value_col: str
    groups: tuple[str, ...]
    paired: bool
    error_bar: str
    scale: str
    y_label: str
    unit_name: str
    width_cm: float


@dataclass(frozen=True)
class GroupSummary:
    name: str
    unit_values: dict[str, float]
    points: tuple[float, ...]
    n: int
    center: float
    error: float
    lower: float
    upper: float
    scale_center: float
    scale_error: float


@dataclass(frozen=True)
class Analysis:
    design: Design
    groups: tuple[GroupSummary, ...]
    paired_units: tuple[str, ...]
    excluded_paired_units: tuple[str, ...]


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value.strip()


def load_design(path: Path) -> Design:
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read design JSON: {exc}") from exc
    obj = _require_mapping(obj, "design")
    columns = _require_mapping(obj.get("columns"), "columns")
    group_col = _require_text(columns.get("group"), "columns.group")
    unit_col = _require_text(columns.get("unit"), "columns.unit")
    value_col = _require_text(columns.get("value"), "columns.value")
    technical_raw = columns.get("technical")
    if technical_raw is None:
        technical_col = None
    else:
        technical_col = _require_text(technical_raw, "columns.technical")

    groups_raw = obj.get("groups")
    if not isinstance(groups_raw, list) or len(groups_raw) < 2:
        raise ValueError("groups must be a list with at least two group names")
    groups = tuple(_require_text(item, f"groups[{i}]") for i, item in enumerate(groups_raw))
    if len(set(groups)) != len(groups):
        raise ValueError("groups must be unique")

    paired = obj.get("paired")
    if not isinstance(paired, bool):
        raise ValueError("paired must be true or false")
    error_bar = _require_text(obj.get("error_bar"), "error_bar").upper()
    if error_bar not in ERROR_LABELS:
        raise ValueError("error_bar must be SD, SEM, or CI95")
    scale = _require_text(obj.get("scale"), "scale").lower()
    if scale not in {"linear", "log"}:
        raise ValueError("scale must be linear or log")
    y_label = _require_text(obj.get("y_label"), "y_label")
    unit_name = _require_text(obj.get("unit_name"), "unit_name")
    width = obj.get("width_cm")
    if isinstance(width, bool) or not isinstance(width, (int, float)):
        raise ValueError("width_cm must be numeric")
    width = float(width)
    if not math.isfinite(width) or width <= 0:
        raise ValueError("width_cm must be a positive finite number")
    return Design(group_col, unit_col, technical_col, value_col, groups, paired,
                  error_bar, scale, y_label, unit_name, width)


def read_records(path: Path, design: Design) -> list[dict[str, str | float]]:
    try:
        handle = path.open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise ValueError(f"cannot read raw CSV: {exc}") from exc
    records: list[dict[str, str | float]] = []
    with handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError("raw CSV has no header")
        headers = [name.strip() if name is not None else "" for name in reader.fieldnames]
        if any(not name for name in headers) or len(set(headers)) != len(headers):
            raise ValueError("raw CSV headers must be non-empty and unique after strip()")
        reader.fieldnames = headers
        required = {design.group_col, design.unit_col, design.value_col}
        missing = sorted(required - set(headers))
        if missing:
            raise ValueError(f"raw CSV missing required columns: {missing}")
        for line_no, row in enumerate(reader, 2):
            group = (row.get(design.group_col) or "").strip()
            if group not in design.groups:
                continue
            raw_value = (row.get(design.value_col) or "").strip()
            if raw_value.lower() in MISSING:
                continue
            try:
                value = float(raw_value)
            except ValueError as exc:
                raise ValueError(f"non-numeric value at CSV line {line_no}: {raw_value!r}") from exc
            if not math.isfinite(value):
                raise ValueError(f"non-finite value at CSV line {line_no}")
            if design.scale == "log" and value <= 0:
                raise ValueError(f"log scale requires positive values (CSV line {line_no}: {value})")
            unit = (row.get(design.unit_col) or "").strip()
            if not unit:
                raise ValueError(f"missing biological unit at CSV line {line_no}")
            records.append({"group": group, "unit": unit, "value": value})
    if not records:
        raise ValueError("no valid target-group records found")
    return records


def _natural_key(value: str) -> tuple[Any, ...]:
    return tuple(int(part) if part.isdigit() else part for part in re.split(r"(\d+)", value))


def _mean(values: list[float]) -> float:
    return math.fsum(values) / len(values)


def analyze(raw_path: Path, design: Design) -> Analysis:
    records = read_records(raw_path, design)
    buckets: dict[str, dict[str, list[float]]] = {group: {} for group in design.groups}
    for record in records:
        group = str(record["group"])
        unit = str(record["unit"])
        value = float(record["value"])
        scaled = math.log10(value) if design.scale == "log" else value
        buckets[group].setdefault(unit, []).append(scaled)

    aggregated = {
        group: {unit: _mean(values) for unit, values in sorted(units.items(), key=lambda item: _natural_key(item[0]))}
        for group, units in buckets.items()
    }
    all_units = set().union(*(set(units) for units in aggregated.values()))
    if design.paired:
        paired_units = tuple(sorted(set.intersection(*(set(units) for units in aggregated.values())), key=_natural_key))
        if not paired_units:
            raise ValueError("paired design has no individuals with data in every target group")
        excluded = tuple(sorted(all_units - set(paired_units), key=_natural_key))
        for group in design.groups:
            aggregated[group] = {unit: aggregated[group][unit] for unit in paired_units}
    else:
        paired_units = ()
        excluded = ()

    summaries: list[GroupSummary] = []
    for group in design.groups:
        unit_values = aggregated[group]
        n = len(unit_values)
        if n < 2:
            raise ValueError(f"group {group!r} has n={n}; at least two independent individuals are required")
        values = list(unit_values.values())
        center_scaled = _mean(values)
        variance = math.fsum((value - center_scaled) ** 2 for value in values) / (n - 1)
        sd = math.sqrt(max(0.0, variance))
        if design.error_bar == "SD":
            error_scaled = sd
        elif design.error_bar == "SEM":
            error_scaled = sd / math.sqrt(n)
        else:
            error_scaled = float(student_t.ppf(0.975, df=n - 1)) * sd / math.sqrt(n)
        lower_scaled = center_scaled - error_scaled
        upper_scaled = center_scaled + error_scaled
        if design.scale == "log":
            points = tuple(10.0 ** value for value in values)
            center = 10.0 ** center_scaled
            lower = 10.0 ** lower_scaled
            upper = 10.0 ** upper_scaled
        else:
            points = tuple(values)
            center = center_scaled
            lower = lower_scaled
            upper = upper_scaled
        summaries.append(GroupSummary(group, unit_values, points, n, center, error_scaled,
                                      lower, upper, center_scaled, error_scaled))
    return Analysis(design, tuple(summaries), paired_units, excluded)


def build_caption(analysis: Analysis) -> str:
    design = analysis.design
    if design.scale == "log":
        center_sentence = ("The center is the geometric mean. All aggregation and error calculations were "
                           "performed on the log10 scale and back-transformed to original units.")
    else:
        center_sentence = "The center is the arithmetic mean."
    if design.error_bar == "SD":
        error_sentence = "Error bars show the sample standard deviation (SD, ddof = 1)."
    elif design.error_bar == "SEM":
        error_sentence = "Error bars show the standard error of the mean (SEM)."
    else:
        error_sentence = "Error bars show the 95% CI calculated with a t distribution (df = n - 1)."
    if design.technical_col:
        point_sentence = ("Each point represents one independent biological individual after averaging the available "
                          f"technical replicates for that individual; n is the number of {design.unit_name} in each group.")
    else:
        point_sentence = (f"Each point represents one independent biological individual; n is the number of "
                          f"{design.unit_name} in each group.")
    pair_sentence = ""
    if design.paired:
        pair_sentence = (" Points from the same individual are connected between adjacent groups, and individuals "
                         "missing any target group were excluded before analysis.")
    sizes = ", ".join(f"{group.name} (n = {group.n})" for group in analysis.groups)
    return " ".join(part.strip() for part in (center_sentence, error_sentence, point_sentence, pair_sentence,
                                                f"Group sample sizes were {sizes}.") if part)


def _contract_fields(contract: Any) -> list[str]:
    """Return field names from the common output_contract representations."""
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except json.JSONDecodeError:
            return []
    if isinstance(contract, list):
        fields: list[str] = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                for key in ("name", "field", "key"):
                    value = item.get(key)
                    if isinstance(value, str) and value.strip():
                        fields.append(value.strip())
                        break
        return list(dict.fromkeys(fields))
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("properties"), dict):
        return [str(key) for key in contract["properties"]]
    if isinstance(contract.get("required_fields"), list):
        return [str(item) for item in contract["required_fields"] if isinstance(item, str)]
    if isinstance(contract.get("required"), list):
        return [str(item) for item in contract["required"] if isinstance(item, str)]
    if isinstance(contract.get("fields"), (list, dict)):
        return _contract_fields(contract["fields"])
    ignored = {"type", "required", "description", "schema_version", "additionalProperties"}
    return [str(key) for key in contract if key not in ignored]


def _case_metadata(raw_path: Path, design_path: Path) -> dict[str, Any]:
    """Read optional platform case metadata without requiring it for plotting."""
    merged: dict[str, Any] = {}
    candidates = [design_path]
    for directory in (design_path.parent, raw_path.parent, Path("/input")):
        candidates.extend(directory / name for name in ("case.json", "input.json"))
    seen: set[Path] = set()
    for path in candidates:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            merged.update(value)
    nested = merged.get("output")
    if isinstance(nested, dict):
        for key in ("case_id", "id", "output_contract"):
            if key not in merged and key in nested:
                merged[key] = nested[key]
    return merged


def _result_payload(analysis: Analysis, caption: str, output_dir: Path,
                    raw_path: Path, design_path: Path) -> dict[str, Any]:
    design = analysis.design
    metadata = _case_metadata(raw_path, design_path)
    group_results = []
    for group in analysis.groups:
        individuals = [
            {"unit": unit, "value": group.points[index], "analysis_value": value}
            for index, (unit, value) in enumerate(group.unit_values.items())
        ]
        group_results.append({
            "group": group.name,
            "n": group.n,
            "individuals": individuals,
            "individual_values": list(group.points),
            "center": group.center,
            "mean": group.center,
            "geometric_mean": group.center if design.scale == "log" else None,
            "center_scaled": group.scale_center,
            "error": group.scale_error,
            "lower": group.lower,
            "upper": group.upper,
            "error_bar": design.error_bar,
        })
    artifacts = {}
    for name in ("figure.svg", "figure.png", "caption.txt", "result.json"):
        path = output_dir / name
        if name != "result.json" and path.is_file():
            raw = path.read_bytes()
            artifacts[name] = {"path": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    case_id = metadata.get("case_id") or metadata.get("id") or design_path.parent.name or raw_path.stem
    payload: dict[str, Any] = {
        "case_id": str(case_id),
        "status": "complete",
        "result": group_results,
        "summary": caption,
        "groups": group_results,
        "statistics": group_results,
        "sample_sizes": {group.name: group.n for group in analysis.groups},
        "n": {group.name: group.n for group in analysis.groups},
        "n_values": {group.name: group.n for group in analysis.groups},
        "paired": design.paired,
        "paired_units": list(analysis.paired_units),
        "excluded_paired_units": list(analysis.excluded_paired_units),
        "scale": design.scale,
        "center_measure": "geometric mean" if design.scale == "log" else "arithmetic mean",
        "error_bar": design.error_bar,
        "error_bar_type": ERROR_LABELS[design.error_bar],
        "figure_svg": "figure.svg",
        "figure_png": "figure.png",
        "figure_svg_path": "figure.svg",
        "figure_png_path": "figure.png",
        "svg": "figure.svg",
        "png": "figure.png",
        "caption": caption,
        "caption_txt": caption,
        "caption_path": "caption.txt",
        "artifacts": artifacts,
        "sources": [raw_path.name, design_path.name],
        "uncertainty": [],
        "change_records": [],
        "derivation": {
            "technical_aggregation": "arithmetic mean of valid technical replicates per independent unit",
            "paired_rule": "intersection of unit IDs across all target groups" if design.paired else "not paired",
            "center_rule": "mean of individual log10 aggregates, back-transformed with 10**x" if design.scale == "log" else "arithmetic mean of individual aggregates",
            "error_rule": {"SD": "sample SD, ddof=1", "SEM": "SD/sqrt(n)",
                           "CI95": "t.ppf(0.975, n-1)*SD/sqrt(n)"}[design.error_bar],
            "scale_of_error_calculation": "log10" if design.scale == "log" else "linear",
        },
    }
    contract = metadata.get("output_contract")
    unknown = [field for field in _contract_fields(contract) if field not in payload]
    for field in unknown:
        payload[field] = None
    if unknown:
        payload["status"] = "partial"
        payload["uncertainty"] = [f"output_contract field has no producer mapping: {field}" for field in unknown]
    return payload


def _axis_limits(analysis: Analysis) -> tuple[float, float]:
    lows = [value for group in analysis.groups for value in (*group.points, group.lower)]
    highs = [value for group in analysis.groups for value in (*group.points, group.upper)]
    lo, hi = min(lows), max(highs)
    if analysis.design.scale == "log":
        if lo <= 0:
            raise ValueError("log-scale limits must remain positive")
        return lo * 0.72, hi * 1.32
    span = hi - lo
    pad = span * 0.08 if span > 0 else max(abs(hi) * 0.1, 1.0)
    lo -= pad
    hi += pad
    if lo > 0 and min(group.points[i] for group in analysis.groups for i in range(group.n)) >= 0:
        lo = max(0.0, lo)
    return lo, hi


def render_figure(analysis: Analysis, svg_path: Path, png_path: Path) -> None:
    design = analysis.design
    plt.rcParams.update({
        "font.family": "Arial",
        "font.size": 7,
        "axes.labelsize": 7,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 7,
        "svg.fonttype": "none",
        "svg.hashsalt": "cellcount-errorbar-final",
        "axes.linewidth": 0.7,
        "lines.linewidth": 0.8,
    })
    crowded = design.width_cm / len(analysis.groups) < 1.6
    height_cm = 8.0 if crowded else min(8.0, max(6.0, design.width_cm * 0.78))
    fig, ax = plt.subplots(figsize=(design.width_cm / 2.54, height_cm / 2.54))
    x = np.arange(len(analysis.groups), dtype=float)

    if design.paired:
        offsets = np.linspace(-0.20, 0.20, len(analysis.paired_units))
        for unit_index, unit in enumerate(analysis.paired_units):
            ys = [group.unit_values[unit] for group in analysis.groups]
            if design.scale == "log":
                ys = [10.0 ** value for value in ys]
            line, = ax.plot(x + offsets[unit_index], ys, color="#7f7f7f", linewidth=0.75, alpha=0.72,
                            marker="None", zorder=1, gid=f"pair-{unit}")
            line.set_gid(f"pair-{unit}")

    for group_index, group in enumerate(analysis.groups):
        n = group.n
        offsets = np.linspace(-0.20, 0.20, n) if n > 1 else np.array([0.0])
        xs = group_index + offsets
        for unit_index, (point_x, point_y) in enumerate(zip(xs, group.points), 1):
            scatter = ax.scatter([point_x], [point_y], s=17, color="#0072B2", edgecolors="white",
                                 linewidths=0.45, zorder=3, gid=f"pts-g{group_index + 1}-u{unit_index}")
            scatter.set_gid(f"pts-g{group_index + 1}-u{unit_index}")
        mean_line, = ax.plot([group_index - 0.12, group_index + 0.12], [group.center, group.center],
                             color="#111111", linewidth=1.25, marker="None", zorder=4,
                             gid=f"mean-g{group_index + 1}")
        mean_line.set_gid(f"mean-g{group_index + 1}")
        container = ax.errorbar(group_index, group.center,
                                yerr=np.array([[group.center - group.lower], [group.upper - group.center]]),
                                fmt="none", ecolor="#111111", elinewidth=0.9, capsize=2.6,
                                capthick=0.9, zorder=2)
        if hasattr(container, "lines"):
            bar_lines = container.lines[2]
            cap_lines = container.lines[1]
        else:
            bar_lines = container.barlinecols
            cap_lines = container.caplines
        bar_lines[0].set_gid(f"err-g{group_index + 1}")
        for cap_index, cap in enumerate(cap_lines):
            cap.set_gid(f"cap-g{group_index + 1}-{cap_index + 1}")

    labels = []
    wrap_width = max(8, min(18, int(design.width_cm * 2.0 / len(analysis.groups))))
    for group in analysis.groups:
        # Vertical labels stay in one column so adjacent groups cannot overlap horizontally.
        wrapped = group.name if crowded else "\n".join(textwrap.wrap(group.name, width=wrap_width)) or group.name
        labels.append(f"{wrapped}\nn = {group.n}")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=90 if crowded else 0,
                       ha="center")
    ax.set_xlim(-0.55, len(analysis.groups) - 0.45)
    ax.set_ylabel(design.y_label)
    if design.scale == "log":
        ax.set_yscale("log")
    ylo, yhi = _axis_limits(analysis)
    ax.set_ylim(ylo, yhi)
    ax.yaxis.grid(True, color="#dddddd", linewidth=0.5, zorder=0)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(axis="both", which="both", length=2.5, width=0.6)

    max_lines = max(label.count("\n") + 1 for label in labels)
    bottom = 0.34 if crowded else min(0.36, 0.13 + 0.045 * max_lines)
    left = 0.20 if design.width_cm < 7 else 0.16
    fig.subplots_adjust(left=left, right=0.985, top=0.96, bottom=bottom)

    # Fit actual rendered labels rather than estimating their extent from character counts.
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    margin_px = 3.0
    x_boxes = [label.get_window_extent(renderer=renderer) for label in ax.get_xticklabels() if label.get_text()]
    if x_boxes:
        lowest = min(box.y0 for box in x_boxes)
        if lowest < margin_px:
            needed = bottom + (margin_px - lowest) / fig.bbox.height
            bottom = min(0.88, needed)
    ylo, yhi = sorted(ax.get_ylim())
    y_labels = [label for label in ax.get_yticklabels()
                if label.get_text() and ylo <= label.get_position()[1] <= yhi]
    y_artists = [ax.yaxis.label, *y_labels]
    y_boxes = [artist.get_window_extent(renderer=renderer) for artist in y_artists if artist.get_text()]
    if y_boxes:
        leftmost = min(box.x0 for box in y_boxes)
        if leftmost < margin_px:
            needed = left + (margin_px - leftmost) / fig.bbox.width
            left = min(0.50, needed)
    fig.subplots_adjust(left=left, bottom=bottom)
    fig.canvas.draw()

    fig.savefig(svg_path, format="svg", metadata={"Date": None, "Creator": "cellcount-errorbar-final"})
    svg_text = svg_path.read_text(encoding="utf-8")
    svg_text = re.sub(r'width="[^"]+"', f'width="{design.width_cm:g}cm"', svg_text, count=1)
    svg_text = re.sub(r'height="[^"]+"', f'height="{height_cm:g}cm"', svg_text, count=1)
    svg_path.write_text(svg_text, encoding="utf-8")
    fig.savefig(png_path, format="png", dpi=600, metadata={"Software": "cellcount-errorbar-final"})
    plt.close(fig)


def run(raw_path: Path, design_path: Path, output_dir: Path) -> Analysis:
    design = load_design(design_path)
    analysis = analyze(raw_path, design)
    caption = build_caption(analysis)
    output_dir.mkdir(parents=True, exist_ok=True)
    import os
    import tempfile
    with tempfile.TemporaryDirectory(prefix=".cellcount-", dir=output_dir) as tmp:
        tmpdir = Path(tmp)
        svg_path = tmpdir / "figure.svg"
        png_path = tmpdir / "figure.png"
        caption_path = tmpdir / "caption.txt"
        result_path = tmpdir / "result.json"
        render_figure(analysis, svg_path, png_path)
        caption_path.write_text(caption + "\n", encoding="utf-8")
        result = _result_payload(analysis, caption, tmpdir, raw_path, design_path)
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        for source in (svg_path, png_path, caption_path, result_path):
            os.replace(source, output_dir / source.name)
    return analysis
