#!/usr/bin/env python3
"""Synthetic bisection candidate for cos(x)-x=0; not author code."""
import argparse
import json
import math

parser = argparse.ArgumentParser()
parser.add_argument("--iterations", type=int, default=60)
args = parser.parse_args()
if args.iterations <= 0:
    parser.error("iterations must be positive")
lower, upper = 0.0, 1.0
for _ in range(args.iterations):
    middle = (lower + upper) / 2.0
    if math.cos(middle) - middle > 0.0:
        lower = middle
    else:
        upper = middle
root = (lower + upper) / 2.0
print(json.dumps({"method": "bisection", "iterations": args.iterations, "root": root, "residual": math.cos(root) - root}))
