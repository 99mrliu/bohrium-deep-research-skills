#!/usr/bin/env python3
"""Create a UTF-16 test copy of the synthetic UTF-8 table; no formal data."""
import argparse
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--source", required=True)
p.add_argument("--destination", required=True)
a = p.parse_args()
text = Path(a.source).read_text(encoding="utf-8")
Path(a.destination).write_bytes(b"\xff\xfe" + text.encode("utf-16-le"))
print(a.destination)
