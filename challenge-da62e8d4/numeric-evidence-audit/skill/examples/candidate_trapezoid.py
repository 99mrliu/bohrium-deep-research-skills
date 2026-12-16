#!/usr/bin/env python3
"""Synthetic trapezoidal integration candidate; not author code."""
import argparse
import json
import math

parser = argparse.ArgumentParser()
parser.add_argument("--n", type=int, default=12)
args = parser.parse_args()
if args.n <= 0:
    parser.error("n must be positive")
step = math.pi / args.n
values = [math.sin(step * index) for index in range(args.n + 1)]
integral = step * (0.5 * values[0] + sum(values[1:-1]) + 0.5 * values[-1])
print(json.dumps({"method": "trapezoid", "n": args.n, "integral": integral}))
