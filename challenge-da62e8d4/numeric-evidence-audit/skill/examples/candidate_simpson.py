#!/usr/bin/env python3
"""Synthetic composite Simpson integration candidate; not author code."""
import argparse
import json
import math

parser = argparse.ArgumentParser()
parser.add_argument("--n", type=int, default=12)
args = parser.parse_args()
if args.n <= 0 or args.n % 2:
    parser.error("n must be positive and even")
step = math.pi / args.n
integral = 0.0
for index in range(args.n + 1):
    weight = 1 if index in (0, args.n) else (4 if index % 2 else 2)
    integral += weight * math.sin(step * index)
integral *= step / 3.0
print(json.dumps({"method": "composite_simpson", "n": args.n, "integral": integral}))
