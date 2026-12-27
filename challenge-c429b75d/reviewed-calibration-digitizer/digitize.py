#!/usr/bin/env python3
"""Required root entrypoint: digitize.py IMAGE META.json OUTPUT_DIR."""
from scripts.digitize import main

if __name__ == "__main__":
    raise SystemExit(main())
