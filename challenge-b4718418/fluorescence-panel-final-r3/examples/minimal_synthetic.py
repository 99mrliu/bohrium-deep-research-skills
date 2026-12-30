#!/usr/bin/env python3
"""Runnable minimal SYNTHETIC example; no real microscopy pixels are used.

Usage: python -X utf8 examples/minimal_synthetic.py WORK_DIR
Creates two 12-bit channels in reverse TIFF page order, runs the root entrypoint,
then executes the independent audit. All generated files stay under WORK_DIR.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -X utf8 examples/minimal_synthetic.py WORK_DIR")
    work = Path(sys.argv[1]).resolve()
    case = work / "input"
    output = work / "output"
    case.mkdir(parents=True, exist_ok=True)
    yy, xx = np.indices((256, 256))
    dapi = np.rint(100 + 3500 * np.exp(-((xx - 90) ** 2 + (yy - 120) ** 2) / 1800)).astype(np.uint16)
    green = np.rint(80 + 3000 * np.exp(-((xx - 165) ** 2 + (yy - 120) ** 2) / 2400)).astype(np.uint16)
    # Physical page 0 is Green and page 1 is DAPI; metadata follows page order.
    Image.fromarray(green).save(case / "synthetic.tif", save_all=True, append_images=[Image.fromarray(dapi)])
    write_json(case / "synthetic.json", {
        "physicalsizex": 100,
        "physicalSizeXUnit": "nm",
        "significantbits": 12,
        "channels": [
            {"name": "Green", "emissionwavelength": 520},
            {"name": "DAPI", "emissionwavelength": 461},
        ],
    })
    write_json(case / "figure.json", {
        "case_id": "synthetic-minimal-001",
        "width_cm": 8.3,
        "samples": [{"name": "Synthetic", "file": "synthetic.tif"}],
    })
    subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "make_figure.py"), str(case), str(output)], check=True, timeout=120)
    subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "scripts" / "audit_figure.py"), str(case), str(output)], check=True, timeout=120)
    print(f"SYNTHETIC example passed: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
