#!/usr/bin/env python3
"""Create an Agent review skeleton bound to the image; never auto-fill pixels."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from digitize import image_dimensions, parse_axis, parse_series, read_context, sha256


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("meta", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    meta, _ = read_context(args.meta)
    axes = {letter: parse_axis(meta, letter) for letter in ("x", "y")}
    specs = parse_series(meta)
    review = {
        "schema_version": 1,
        "image_sha256": sha256(args.image),
        "image_size": list(image_dimensions(args.image)),
        "reviewed_by": "TODO: identify the reviewing Agent",
        "visual_notes": "TODO: describe the axes, colors, line/bar shapes and ambiguities actually seen",
        "plot_box": [0, 0, 0, 0],
        "axes": {
            letter: {
                "ticks": [{"value": value, "pixel": None} for value in axes[letter]["values"]],
                "endpoint_pixels": {"low": None, "high": None},
            } for letter in ("x", "y")
        },
        "series": [
            {"name": spec["name"], "pixel_points": [], "points": []} if spec["kind"] == "line"
            else {"name": spec["name"], "pixel_bars": [], "bars": []}
            for spec in specs
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
