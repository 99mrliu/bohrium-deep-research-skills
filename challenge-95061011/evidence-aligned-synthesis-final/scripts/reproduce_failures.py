#!/usr/bin/env python3
"""Reproduce expected failure modes without weakening normal comparison output."""
from __future__ import annotations

import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from compare_estimands import run  # noqa: E402
from estimand_core import OperationBlocked, SchemaError, load_json  # noqa: E402


def main() -> int:
    checks = []
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        input_root = root / "input"
        work = root / "work"
        shutil.copytree(ROOT / "example" / "input", input_root)
        shutil.copytree(ROOT / "example" / "work", work)
        envelope = load_json(work / "estimands.json")

        try:
            run(input_root, work, root / "strict-output", strict_operations=True)
        except OperationBlocked as exc:
            checks.append({"case": "fake_pooling_strict_mode", "expected": "OperationBlocked",
                           "observed": str(exc), "pass": True})
        else:
            checks.append({"case": "fake_pooling_strict_mode", "pass": False})

        bad_quote = copy.deepcopy(envelope)
        bad_quote["synthesis_topics"][0]["claims"][0]["evidence"][0]["quote"] = "Invented quotation"
        (work / "estimands.json").write_text(json.dumps(bad_quote, ensure_ascii=False), encoding="utf-8")
        try:
            run(input_root, work, root / "bad-quote-output")
        except SchemaError as exc:
            checks.append({"case": "nonexact_claim_quote", "expected": "SchemaError",
                           "observed": str(exc), "pass": True})
        else:
            checks.append({"case": "nonexact_claim_quote", "pass": False})

        missing_topics = copy.deepcopy(envelope)
        missing_topics.pop("synthesis_topics")
        (work / "estimands.json").write_text(json.dumps(missing_topics, ensure_ascii=False), encoding="utf-8")
        result = run(input_root, work, root / "missing-topics-output")
        checks.append({"case": "missing_synthesis_topics", "expected": "partial",
                       "observed": result["status"], "pass": result["status"] == "partial"})

        disagreement = copy.deepcopy(envelope)
        topic = disagreement["synthesis_topics"][0]
        topic["claims"][1]["polarity"] = "opposes"
        topic["claims"][1]["direction"] = "increase"
        topic["explanations"] = []
        (work / "estimands.json").write_text(json.dumps(disagreement, ensure_ascii=False), encoding="utf-8")
        result = run(input_root, work, root / "disagreement-output")
        checks.append({"case": "unexplained_disagreement", "expected": "partial",
                       "observed": result["status"], "pass": result["status"] == "partial"})

    print(json.dumps({"failure_reproduction": "PASS" if all(item["pass"] for item in checks) else "FAIL",
                      "checks": checks}, ensure_ascii=False, indent=2))
    return 0 if all(item["pass"] for item in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
