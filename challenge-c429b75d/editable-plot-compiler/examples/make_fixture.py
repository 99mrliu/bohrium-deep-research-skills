#!/usr/bin/env python3
"""Create a synthetic grouped-bar chart; never an official test input."""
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
    labels = ["Before", "During", "After"]
    centers = np.arange(3)
    observed = {"control": [28.0, 47.0, 61.0], "intervention": [35.0, 63.0, 82.0]}
    colors = {"control": "#56B4E9", "intervention": "#CC79A7"}
    fig, ax = plt.subplots(figsize=(7.2, 4.8), dpi=130)
    for offset, name in zip((-0.18, 0.18), observed):
        ax.bar(centers + offset, observed[name], width=0.32, color=colors[name], label=name)
    ax.set(xticks=centers, xticklabels=labels, ylim=(0, 100), xlabel="Stage", ylabel="Score (%)")
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.legend(loc="upper left", frameon=False)
    fig.tight_layout()
    fig.savefig(args.image)
    plt.close(fig)
    with args.truth.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series", "x", "y"])
        for offset, name in zip((-0.18, 0.18), observed):
            for center, y in zip(centers, observed[name]):
                writer.writerow([name, format(center + offset, ".8g"), format(y, ".8g")])
    print("Synthetic example only; no official benchmark claim.")


if __name__ == "__main__":
    main()
