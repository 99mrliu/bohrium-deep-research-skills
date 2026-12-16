#!/usr/bin/env python3
"""Synthetic Newton candidate for cos(x)-x=0; not author code."""
import argparse
import json
import math

parser = argparse.ArgumentParser()
parser.add_argument("--iterations", type=int, default=20)
args = parser.parse_args()
if args.iterations <= 0:
    parser.error("iterations must be positive")
root = 0.5
for _ in range(args.iterations):
    root = root - (math.cos(root) - root) / (-math.sin(root) - 1.0)
print(json.dumps({"method": "newton", "iterations": args.iterations, "root": root, "residual": math.cos(root) - root}))
