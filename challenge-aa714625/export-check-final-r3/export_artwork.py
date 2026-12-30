#!/usr/bin/env python3
"""Export a matplotlib make_figure() script and preflight the actual output."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import traceback
import warnings
from pathlib import Path

# Avoid GUI backends and make font/cache behavior reproducible.
os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("SOURCE_DATE_EPOCH", "0")

from artwork_core import (build_preflight, export_file, load_config, load_figure,
                          prepare_figure, sha256)
from result_contract import build_result, write_result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requirements", type=Path)
    parser.add_argument("plot_script", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args(argv)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    cfg = None
    try:
        cfg = load_config(args.requirements.resolve())
        script = args.plot_script.resolve()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fig = load_figure(script)
            try:
                prepare_figure(fig, cfg)
                target = output / cfg["file_name"]
                target.unlink(missing_ok=True)
                with tempfile.TemporaryDirectory(prefix=".artwork-", dir=output) as temporary:
                    staged = Path(temporary) / cfg["file_name"]
                    export_file(fig, cfg, staged)
                    os.replace(staged, target)
                report = build_preflight(target, cfg)
            finally:
                import matplotlib.pyplot as plt
                plt.close(fig)
        report["source"] = {"requirements_sha256": sha256(args.requirements),
                            "plot_script_sha256": sha256(script)}
        report["measurement"]["file_sha256"] = sha256(target)
        (output / "preflight.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        write_result(output / "result.json",
                     build_result(args.requirements.resolve(), cfg, report, output_dir=output))
        print(json.dumps({"file": cfg["file_name"], "all_pass": report["all_pass"],
                          "failed": [k for k, v in report["checks"].items() if not v["pass"]]}, ensure_ascii=False))
        return 0 if report["all_pass"] else 2
    except Exception as exc:
        # Validation may fail before load_config returns. Retain the raw case identity
        # and output_contract so even a failed run emits the required result shape.
        if cfg is None:
            try:
                raw_cfg = json.loads(args.requirements.read_text(encoding="utf-8"))
                if isinstance(raw_cfg, dict):
                    cfg = raw_cfg
            except (OSError, ValueError, TypeError):
                pass
        failure = {"file": cfg.get("file_name") if cfg else None, "checks": {}, "all_pass": False,
                   "error": {"type": type(exc).__name__, "message": str(exc),
                             "traceback": traceback.format_exc()}}
        (output / "preflight.json").write_text(
            json.dumps(failure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_result(output / "result.json",
                     build_result(args.requirements.resolve(), cfg or {}, failure,
                                  status="failed", output_dir=output))
        print(f"export failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
