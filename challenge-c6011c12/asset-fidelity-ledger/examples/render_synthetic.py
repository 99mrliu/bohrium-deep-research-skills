#!/usr/bin/env python3
"""Synthetic fixture renderer used only to exercise the bundled audit end to end."""
import argparse
import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["svg.fonttype"] = "none"
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Ellipse, FancyArrowPatch, Polygon, Rectangle

COLORS = {"ink": "#17324D", "background": "#F7FAFC", "reactor": "#168C96",
          "sensor": "#D9822B", "cell": "#67A05B"}


def reactor(ax, x, y):
    ax.add_patch(Rectangle((x - 0.065, y - 0.095), 0.13, 0.17,
                           facecolor=COLORS["reactor"], edgecolor=COLORS["ink"], linewidth=2.2))
    ax.add_patch(Ellipse((x, y + 0.075), 0.13, 0.045,
                         facecolor=COLORS["background"], edgecolor=COLORS["ink"], linewidth=2.2))


def sensor(ax, x, y):
    points = [(x, y + 0.115), (x + 0.075, y + 0.05), (x + 0.075, y - 0.065),
              (x, y - 0.12), (x - 0.075, y - 0.065), (x - 0.075, y + 0.05)]
    ax.add_patch(Polygon(points, closed=True, facecolor=COLORS["sensor"],
                         edgecolor=COLORS["ink"], linewidth=2.2))
    ax.add_patch(Circle((x, y), 0.038, facecolor=COLORS["background"],
                        edgecolor=COLORS["ink"], linewidth=2.2))


def cell(ax, x, y):
    ax.add_patch(Circle((x, y), 0.105, facecolor=COLORS["cell"],
                        edgecolor=COLORS["ink"], linewidth=2.2))
    ax.add_patch(Circle((x + 0.015, y + 0.01), 0.035, facecolor=COLORS["sensor"],
                        edgecolor=COLORS["ink"], linewidth=2.2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    (args.out / "figures").mkdir(parents=True, exist_ok=True)
    for figure_id, title in (("overview", "Synthetic overview"), ("detail", "Synthetic detail")):
        fig, ax = plt.subplots(figsize=(10, 5.625), facecolor=COLORS["background"])
        ax.set(xlim=(0, 1), ylim=(0, 1))
        ax.axis("off")
        ax.set_facecolor(COLORS["background"])
        ax.text(0.5, 0.91, title, ha="center", va="center", fontsize=20,
                fontweight="bold", color=COLORS["ink"], family="DejaVu Sans")
        xs = [0.19, 0.50, 0.81]
        for start, end in zip(xs, xs[1:]):
            ax.add_patch(FancyArrowPatch((start + 0.09, 0.52), (end - 0.09, 0.52),
                                         arrowstyle="-|>", mutation_scale=18,
                                         linewidth=2.2, color=COLORS["ink"]))
        for draw, x, label in zip((reactor, sensor, cell), xs, ("Reactor", "Sensor", "Cell")):
            draw(ax, x, 0.52)
            ax.text(x, 0.29, label, ha="center", fontsize=13,
                    color=COLORS["ink"], family="DejaVu Sans")
        fig.savefig(args.out / "figures" / f"{figure_id}.png", dpi=160,
                    facecolor=fig.get_facecolor(), bbox_inches=None)
        fig.savefig(args.out / "figures" / f"{figure_id}.svg",
                    facecolor=fig.get_facecolor(), bbox_inches=None)
        plt.close(fig)
    example_dir = Path(__file__).resolve().parent
    for name in ("asset_mapping.json", "style_config.json"):
        shutil.copyfile(example_dir / name, args.out / name)
    print(f"synthetic fixture figures written to {args.out / 'figures'}")


if __name__ == "__main__":
    main()
