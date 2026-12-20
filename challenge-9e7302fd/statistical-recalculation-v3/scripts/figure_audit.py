#!/usr/bin/env python3
"""Render a labelled reconstruction and compare explicit figure/text values."""
import argparse
import hashlib
import json
import math
import os
import sys


def write_json(path, value):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, path)


def numeric(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    try:
        with open(args.spec, encoding="utf-8") as handle:
            spec = json.load(handle)
        os.makedirs(args.out_dir, exist_ok=True)
        comparisons = []
        for index, item in enumerate(spec.get("comparisons", []), 1):
            reported = numeric(item.get("reported_value"), "reported_value")
            plotted = numeric(item.get("plotted_value"), "plotted_value")
            tolerance = numeric(item.get("tolerance", 0), "tolerance")
            if tolerance < 0:
                raise ValueError("tolerance must be nonnegative")
            difference = plotted - reported
            comparisons.append({"comparison_id": item.get("comparison_id", f"C{index:03d}"),
                                "label": item.get("label"), "unit": item.get("unit"),
                                "location": item.get("location"), "source_quote": item.get("source_quote"),
                                "source_file": item.get("source_file"),
                                "reported_value": reported, "plotted_value": plotted,
                                "difference_plotted_minus_reported": difference, "tolerance": tolerance,
                                "status": "match" if abs(difference) <= tolerance else "mismatch"})
        output = {"figure_id": spec.get("figure_id", "figure"), "title": spec.get("title"),
                  "status": "issues_found" if any(x["status"] == "mismatch" for x in comparisons) else "checked",
                  "scope": "Reconstruction from explicitly extracted summaries; not the original figure and not pixel-level provenance.",
                  "comparisons": comparisons, "reconstruction": None, "render_error": None}
        original = spec.get("original_figure")
        if original:
            with open(original, "rb") as handle:
                output["original_figure_sha256"] = hashlib.sha256(handle.read()).hexdigest()
            output["visual_comparison"] = spec.get("visual_comparison", "Agent must inspect the original and reconstruction; textual assertion not supplied")
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            from matplotlib import font_manager
            available_fonts = {font.name for font in font_manager.fontManager.ttflist}
            preferred = [name for name in ("PingFang SC", "Arial Unicode MS", "Noto Sans CJK SC", "SimHei") if name in available_fonts]
            if preferred:
                matplotlib.rcParams["font.sans-serif"] = preferred + ["DejaVu Sans"]
            matplotlib.rcParams["axes.unicode_minus"] = False
            figure, axis = plt.subplots(figsize=(7.2, 4.6), dpi=160)
            for series in spec.get("series", []):
                x_values = series.get("x", [])
                y_values = [numeric(v, "series y") for v in series.get("y", [])]
                if len(x_values) != len(y_values) or not y_values:
                    raise ValueError("each series requires equally sized nonempty x and y")
                label = series.get("label")
                errors = series.get("yerr")
                if series.get("kind", "bar") == "line":
                    axis.errorbar(x_values, y_values, yerr=errors, marker="o", capsize=4, label=label)
                else:
                    positions = list(range(len(y_values)))
                    axis.bar(positions, y_values, yerr=errors, capsize=4, label=label, alpha=0.8)
                    axis.set_xticks(positions, x_values)
            axis.set_title(spec.get("title", "Synthetic/extracted numerical reconstruction"))
            axis.set_xlabel(spec.get("x_label", ""))
            axis.set_ylabel(spec.get("y_label", ""))
            if spec.get("series") and any(s.get("label") for s in spec["series"]):
                axis.legend()
            axis.spines[["top", "right"]].set_visible(False)
            figure.tight_layout()
            image_path = os.path.join(args.out_dir, "reconstruction.png")
            figure.savefig(image_path)
            plt.close(figure)
            output["reconstruction"] = os.path.basename(image_path)
        except (ImportError, OSError, ValueError) as exc:
            output["render_error"] = str(exc)
            output["status"] = "partial"
        write_json(os.path.join(args.out_dir, "comparison.json"), output)
        print(json.dumps({"comparison": os.path.join(args.out_dir, "comparison.json"),
                          "reconstruction": output["reconstruction"], "status": output["status"]}, ensure_ascii=False))
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
