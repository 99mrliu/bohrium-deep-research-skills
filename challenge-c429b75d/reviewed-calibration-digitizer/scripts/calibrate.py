#!/usr/bin/env python3
"""Produce a reviewable automatic calibration suggestion; never claim visual review."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from digitize import detect_frame, dump_json, load_json, parse_axis


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("meta", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    meta = load_json(args.meta)
    image = Image.open(args.image).convert("RGB")
    rgb = np.asarray(image)
    box, confidence, notes = detect_frame(rgb)
    ticks = {}
    for letter, endpoints in (("x", (box[0], box[2])), ("y", (box[3], box[1]))):
        axis = parse_axis(meta, letter)
        values = np.array(axis["values"], dtype=float)
        if axis["scale"] == "log":
            transformed = np.log10(values)
            low, high = np.log10(axis["min"]), np.log10(axis["max"])
        else:
            transformed = values
            low, high = axis["min"], axis["max"]
        fractions = (transformed - low) / (high - low)
        pixels = endpoints[0] + fractions * (endpoints[1] - endpoints[0])
        ticks[f"{letter}_ticks"] = [[float(value), float(pixel)] for value, pixel in zip(values, pixels)]
    document = {"image_sha256": hashlib.sha256(args.image.read_bytes()).hexdigest(),
                "plot_box": box, **ticks, "legend_boxes": [],
                "auto_frame_confidence": confidence, "notes": notes,
                "visual_review_required": True,
                "instruction": "Open the source image. Correct box/ticks and add legend boxes before setting DIGITIZE_CALIBRATION."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    dump_json(args.output, document)
    print(json.dumps({"output": str(args.output), "confidence": confidence, "visual_review_required": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
