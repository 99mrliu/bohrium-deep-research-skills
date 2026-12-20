#!/usr/bin/env python3
"""Read a real case, write an early result, and build a source locator corpus."""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

from nano_lib import (
    SCHEMA_VERSION,
    change_record,
    initial_result,
    load_json,
    prepare_corpus,
    public_source,
    write_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"), help="Directory containing case.json, task.md, and materials")
    parser.add_argument("--work", type=Path, default=Path("/app/work"), help="Writable working directory")
    parser.add_argument("--output", type=Path, default=Path("/app/output"), help="Final output directory")
    return parser.parse_args()


def emergency_result(output: Path, case_id: str, message: str) -> None:
    result = {
        "case_id": case_id,
        "status": "error",
        "assertions": [],
        "sources": [],
        "uncertainties": ["Case preparation failed before semantic analysis."],
        "change_records": [change_record("preparation_failed", message)],
        "warnings": [],
        "errors": [message],
        "audit_summary": {"semantic_verification": "not_performed"},
    }
    write_json(output / "result.json", result)


def main() -> int:
    args = parse_args()
    case_id = "unknown-case"
    try:
        args.work.mkdir(parents=True, exist_ok=True)
        args.output.mkdir(parents=True, exist_ok=True)
        case = load_json(args.input / "case.json")
        if not isinstance(case, dict):
            raise ValueError("case.json must contain a JSON object")
        case_id = str(case.get("case_id", case.get("id", "unknown-case")))
        task_text = (args.input / "task.md").read_text(encoding="utf-8")
        contract = case.get("output_contract")
        if contract is None and isinstance(case.get("output"), dict):
            contract = case["output"].get("output_contract")
        result, schema = initial_result(case, contract, task_text)
        # This write intentionally precedes PDF/text extraction.
        write_json(args.output / "result.json", result)
        write_json(args.work / "result_skeleton.json", result)
        write_json(args.work / "output_schema.json", schema)

        corpus = prepare_corpus(case, args.input, task_text)
        write_json(args.work / "corpus.json", corpus)
        template = {
            "schema_version": SCHEMA_VERSION,
            "synthetic": False,
            "instructions": "Agent: read corpus.json and task.md; semantically author atomic assertions. Do not use regex as a substitute for reading. Populate source_metadata only from actual evidence. Use result_overrides for dynamically declared fields not covered by canonical fields.",
            "source_metadata": {},
            "result_overrides": {},
            "assertions": [],
        }
        write_json(args.work / "assertions.template.json", template)

        result["sources"] = [public_source(source) for source in corpus["sources"]]
        result["warnings"] = list(corpus["extraction_warnings"])
        result["uncertainties"] = [
            "No agent-authored assertions have been audited yet.",
            "Literal source extraction does not establish scientific entailment.",
        ]
        if not corpus["sources"]:
            result["status"] = "error"
            result["errors"] = ["No readable text or PDF source material was prepared."]
        result["change_records"].append(change_record("materials_prepared", f"Prepared {len(corpus['sources'])} source(s); assertion extraction remains agent-authored."))
        result["audit_summary"] = {
            "stage": "prepared",
            "source_count": len(corpus["sources"]),
            "assertion_count": 0,
            "semantic_verification": "not_performed",
        }
        write_json(args.output / "result.json", result)
        write_json(args.work / "run_state.json", {
            "schema_version": SCHEMA_VERSION,
            "stage": "prepared",
            "case_id": case.get("case_id", case.get("id", "unknown-case")),
            "next_step": "Read corpus.json and create assertions.json, then run audit_assertions.py.",
            "extraction_warnings": corpus["extraction_warnings"],
        })
        print(json.dumps({"stage": "prepared", "sources": len(corpus["sources"]), "result": str(args.output / "result.json")}, ensure_ascii=False))
        return 0 if corpus["sources"] else 3
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        try:
            emergency_result(args.output, case_id, message)
        except Exception:
            pass
        traceback.print_exc(file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
