#!/usr/bin/env python3
"""Build SYNTHETIC valid and intentionally invalid drafts from the real index."""

import argparse
import copy
import json
import sys
from pathlib import Path


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Create demo drafts; all content is SYNTHETIC.")
    parser.add_argument("--index", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--invalid-output", required=True)
    parser.add_argument("--gap-output", required=True)
    parser.add_argument("--conflict-output", required=True)
    parser.add_argument("--conflict-invalid-output", required=True)
    args = parser.parse_args(argv)
    try:
        index = json.loads(Path(args.index).read_text(encoding="utf-8"))
        units = index["units"]
        release = next(
            unit
            for unit in units
            if unit["path"].endswith("notes.md") and "The active release is release-B." in unit["text"]
        )
        alpha = next(
            unit
            for unit in units
            if unit["path"].endswith("memo.docx")
            and unit["locator"].get("table") == 1
            and "alpha=17" in unit["text"]
        )
        old_release = next(
            unit for unit in units
            if unit["path"].endswith("old-copy.txt") and "The active release is release-A." in unit["text"]
        )
        draft = {
            "case_id": index["case"]["case_id"],
            "status": "complete",
            "summary": "SYNTHETIC: release-B is active and alpha=17.",
            "answers": [
                {
                    "question": "SYNTHETIC: Which release is active, and what is alpha?",
                    "answer": "SYNTHETIC: release-B is active; alpha=17.",
                    "citations": [
                        {
                            "evidence_id": release["evidence_id"],
                            "quote": "The active release is release-B.",
                            "locator": release["locator"],
                            "claim_ids": ["release"],
                        },
                        {
                            "evidence_id": alpha["evidence_id"],
                            "quote": "alpha=17",
                            "locator": alpha["locator"],
                            "claim_ids": ["alpha"],
                        },
                    ],
                    "claims": [
                        {"id": "release", "text": "SYNTHETIC: release-B is active.", "citation_indices": [0]},
                        {"id": "alpha", "text": "SYNTHETIC: alpha=17.", "citation_indices": [1]},
                    ],
                }
            ],
            "uncertainty": [
                "SYNTHETIC demonstration only; substring validation does not establish semantic entailment."
            ],
            "errors": [],
            "change_records": [{"action": "draft", "detail": "SYNTHETIC citations copied from indexed units"}],
            "case_metadata_refs": [{
                "path": "case.json",
                "pointer": "/metadata/version_authority",
                "quote": index["case"]["metadata"]["metadata"]["version_authority"],
            }],
        }
        invalid = copy.deepcopy(draft)
        invalid["answers"][0]["citations"][0]["quote"] = "The active release is release-Z."
        gap = copy.deepcopy(draft)
        gap["summary"] = "SYNTHETIC: no evidence for the requested nonexistent measurement."
        gap["answers"] = [
            {
                "question": "SYNTHETIC: What is the value of zxqvnoexisting80dd5ddc?",
                "answer": "SYNTHETIC: no supporting evidence was found in the indexed readable library.",
                "status": "no_evidence",
                "citations": [],
                "evidence_gap": {
                    "missing": "A material field or statement defining zxqvnoexisting80dd5ddc.",
                    "searched": [
                        "Exact lexical query zxqvnoexisting80dd5ddc returned status=empty over all native evidence units."
                    ],
                },
            }
        ]
        gap["change_records"] = [
            {
                "action": "negative_search",
                "detail": "SYNTHETIC empty result retained in work/search_empty.json; no citation fabricated.",
            }
        ]
        conflict = {
            "case_id": index["case"]["case_id"],
            "status": "complete",
            "summary": "SYNTHETIC: two copies disagree and no authoritative resolution is present in this draft.",
            "answers": [{
                "question": "SYNTHETIC: Which release is active?",
                "answer": "SYNTHETIC: uncertain; the readable copies conflict.",
                "status": "uncertain",
                "citations": [
                    {"evidence_id": release["evidence_id"], "quote": "The active release is release-B.", "claim_ids": ["b"]},
                    {"evidence_id": old_release["evidence_id"], "quote": "The active release is release-A.", "claim_ids": ["a"]},
                ],
                "claims": [
                    {"id": "b", "text": "SYNTHETIC: one copy says release-B.", "citation_indices": [0]},
                    {"id": "a", "text": "SYNTHETIC: another copy says release-A.", "citation_indices": [1]},
                ],
                "conflicts": [{
                    "id": "release-conflict",
                    "topic": "SYNTHETIC active release",
                    "sides": [
                        {"id": "side-b", "text": "release-B", "citation_indices": [0]},
                        {"id": "side-a", "text": "release-A", "citation_indices": [1]},
                    ],
                    "resolution": {"status": "unresolved", "reason": "SYNTHETIC: authority not established."},
                }],
                "uncertainty": ["SYNTHETIC: need an authoritative administrative note to resolve the conflict."],
            }],
            "uncertainty": ["SYNTHETIC unresolved conflict; no version chosen."],
            "errors": [],
            "change_records": [{"action": "conflict_review", "detail": "SYNTHETIC both sides retained with exact citations"}],
        }
        conflict_invalid = copy.deepcopy(conflict)
        conflict_invalid["answers"][0]["conflicts"][0]["sides"][1]["citation_indices"] = [99]
        write(Path(args.output), draft)
        write(Path(args.invalid_output), invalid)
        write(Path(args.gap_output), gap)
        write(Path(args.conflict_output), conflict)
        write(Path(args.conflict_invalid_output), conflict_invalid)
    except (OSError, ValueError, KeyError, StopIteration) as exc:
        print("make_answers: fatal: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
