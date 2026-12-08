#!/usr/bin/env python3
"""Generate an original synthetic log-y chart and its private verification truth."""
import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    args = parser.parse_args()
    args.image.parent.mkdir(parents=True, exist_ok=True)
    x = np.linspace(0.0, 10.0, 1001)
    series = [
        ("control", "#0072B2", 10.0 * np.exp(0.12 * x) * (1.0 + 0.24 * np.sin(1.25 * x)), "-"),
        ("treatment A", "#D55E00", 4.0 * np.exp(0.28 * x), "--"),
        ("treatment B", "#009E73", 80.0 * np.exp(0.05 * x) * (1.0 + 0.20 * np.cos(1.1 * x)), ":"),
    ]
    fig, ax = plt.subplots(figsize=(8.0, 5.0), dpi=120)
    for name, color, y, style in series:
        ax.plot(x, y, label=name, color=color, linestyle=style, linewidth=2.0)
    ax.set(xlim=(0, 10), ylim=(1, 1000), yscale="log", xlabel="Time (h)", ylabel="Response (a.u.)")
    ax.set_xticks([0, 2, 4, 6, 8, 10])
    ax.set_yticks([1, 10, 100, 1000])
    ax.legend(loc="upper left", frameon=False)
    fig.tight_layout()
    fig.savefig(args.image)
    plt.close(fig)
    with args.truth.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series", "x", "y"])
        for name, _, y, _ in series:
            writer.writerows((name, format(xv, ".10g"), format(yv, ".10g")) for xv, yv in zip(x, y))
    print("Synthetic example only; not an official benchmark case.")


if __name__ == "__main__":
    main()
